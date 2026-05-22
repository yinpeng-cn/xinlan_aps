from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class ImageElementModel(ModelMixin, UserMixin):
    __tablename__ = "img_element"
    __table_args__ = {"comment": "印花元素库"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="image_design", index=True)
    element_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    element_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="pattern", index=True)
    tags: Mapped[dict | None] = mapped_column(JSON, default=dict)
    object_path: Mapped[str] = mapped_column(String(300), nullable=False)
    feature_snapshot: Mapped[dict | None] = mapped_column(JSON, default=dict)


class ImageGenerationJobModel(ModelMixin, UserMixin):
    __tablename__ = "img_generation_job"
    __table_args__ = {"comment": "AI图案生成任务"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="image_design", index=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    prompt: Mapped[str] = mapped_column(String(1000), nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), default="demo-diffusion-v1")
    input_elements: Mapped[dict | None] = mapped_column(JSON, default=dict)
    parameter_snapshot: Mapped[dict | None] = mapped_column(JSON, default=dict)
    job_status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    result_object: Mapped[str | None] = mapped_column(String(300), default=None)


class ImageDesignSchemeModel(ModelMixin, UserMixin):
    __tablename__ = "img_design_scheme"
    __table_args__ = {"comment": "印花设计方案"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="image_design", index=True)
    scheme_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scheme_name: Mapped[str] = mapped_column(String(120), nullable=False)
    current_version: Mapped[str] = mapped_column(String(32), default="v1")
    scheme_status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    preview_object: Mapped[str | None] = mapped_column(String(300), default=None)
    review_summary: Mapped[dict | None] = mapped_column(JSON, default=dict)
    approved_time: Mapped[DateTime | None] = mapped_column(DateTime, default=None)


class ImageProcessOutputModel(ModelMixin, UserMixin):
    __tablename__ = "img_process_output"
    __table_args__ = {"comment": "印花工艺输出"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="image_design", index=True)
    scheme_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    output_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    colorway: Mapped[str] = mapped_column(String(80), default="standard")
    output_object: Mapped[str] = mapped_column(String(300), nullable=False)
    plm_sync_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    plm_message: Mapped[str | None] = mapped_column(String(300), default=None)
