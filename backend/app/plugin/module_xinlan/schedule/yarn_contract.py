"""Shared yarn supply contract for batch validation and formal resource holds."""

def assess_yarn_supply(yarns):
    if not yarns:
        return dict(level="hard", state="bad", status="缺少批次用纱", detail="批次选纱、精确订单工艺卡及有效BOM均未提供用纱，不能按产品参数猜测。")
    warnings=[]
    codes=[]
    for yarn in yarns:
        code=yarn.get("material_code")
        if not code or not yarn.get("requirement_known") or not yarn.get("inventory_data_synced"):
            reason="缺少纱线编码" if not code else "缺少有效用纱定额" if not yarn.get("requirement_known") else "原纱供给数据未同步"
            return dict(level="hard", state="bad", status=reason, detail=f"纱线 {code or '未提供'}：{reason}，不能正式排产。")
        codes.append(str(code))
        if yarn.get("has_shortage") or yarn.get("has_spot_shortage"):
            warnings.append(f"{code} 现货缺口 {yarn.get('spot_shortage_qty', yarn.get('shortage_qty'))} {yarn.get('quantity_unit') or 'KG'}")
    return dict(level="soft" if warnings else "hard", state="warn" if warnings else "ok",
                status="批次用纱存在最晚备齐风险" if warnings else "批次用纱齐套",
                detail="；".join(warnings) + "；已有同步记录的数量缺口保留为供应风险，开工前必须实际齐套。" if warnings
                       else "同批次选纱/订单工艺卡口径：" + "、".join(codes) + "，各项需求均已覆盖。")
