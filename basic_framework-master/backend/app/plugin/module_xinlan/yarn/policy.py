"""Per-material safety overrides, independent of ERP material snapshots."""
import json
from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from app.core.exceptions import CustomException


class InventoryPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    safety_stock: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=3)
    purchase_lead_days: int = Field(ge=1, le=3650)
    version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator('reason')
    @classmethod
    def reason_not_blank(cls, value):
        if not value.strip():
            raise ValueError('请输入调整原因')
        return value.strip()


class InventoryPolicy:
    @staticmethod
    async def load(session, tenant_id):
        return {r['material_id']: dict(r) for r in (await session.execute(text(
            'SELECT * FROM public.xinlan_yarn_inventory_policy WHERE tenant_id=:tenant'
        ), {'tenant': tenant_id})).mappings()}

    @staticmethod
    async def save(session, tenant_id, material_id, data, actor):
        if not actor or not actor.get('id') or not actor.get('username'):
            raise CustomException(msg='缺少真实认证用户', status_code=401)
        if not await session.scalar(text("""SELECT id FROM public.xinlan_material
             WHERE tenant_id=:tenant AND id=:material AND material_type='YARN'"""),
             {'tenant': tenant_id, 'material': material_id}):
            raise CustomException(msg='当前租户的纱线不存在', status_code=404)
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'),
                              {'key': f'yarn-policy:{tenant_id}:{material_id}'})
        old = (await session.execute(text("""SELECT * FROM public.xinlan_yarn_inventory_policy
              WHERE tenant_id=:tenant AND material_id=:material FOR UPDATE"""),
              {'tenant': tenant_id, 'material': material_id})).mappings().first()
        if data.version != (old['version'] if old else 0):
            raise CustomException(msg='安全库存参数已变化，请刷新后调整', status_code=409)
        logs = list(old['change_logs'] if old else [])
        values = {'safety_stock': str(data.safety_stock) if data.safety_stock is not None else None,
                  'purchase_lead_days': data.purchase_lead_days}
        previous = {k: str(old[k]) if isinstance(old[k], Decimal) else old[k] for k in values} if old else {}
        logs.append({'time': datetime.now(timezone.utc).isoformat(), 'actor': actor,
                     'reason': data.reason, 'oldValue': previous, 'newValue': values})
        row = (await session.execute(text("""INSERT INTO public.xinlan_yarn_inventory_policy
          (tenant_id,material_id,safety_stock,purchase_lead_days,version,change_logs)
          VALUES (:tenant,:material,:safety,:lead,1,CAST(:logs AS jsonb))
          ON CONFLICT (tenant_id,material_id) DO UPDATE SET
            safety_stock=EXCLUDED.safety_stock,purchase_lead_days=EXCLUDED.purchase_lead_days,
            version=xinlan_yarn_inventory_policy.version+1,change_logs=EXCLUDED.change_logs
          RETURNING *"""), {'tenant':tenant_id,'material':material_id,'safety':data.safety_stock,
                             'lead':data.purchase_lead_days,'logs':json.dumps(logs,ensure_ascii=False)})).mappings().one()
        return dict(row)
