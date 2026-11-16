from app.plugin.module_xinlan.schedule.service import ScheduleService


def test_yarn_display_fields_use_order_card_when_material_is_code_only():
    result = ScheduleService._yarn_display_fields(
        {"material_code": "0101355", "material_name": "0101355", "specification": "8"},
        {"fiber": "莫代尔", "yarn_count": "M40S", "color": "浅杏", "brand": "赛得利纤维"},
    )

    assert result["display_name"] == "莫代尔纱"
    assert result["display_specification"] == "M40S 浅杏"
    assert result["supplier"] == "赛得利纤维"


def test_yarn_display_fields_keep_maintained_material_name_and_specification():
    result = ScheduleService._yarn_display_fields(
        {"material_code": "Y001", "material_name": "棉纱", "specification": "C32/2"},
        {"fiber": "棉", "yarn_count": "32S", "color": "白色", "brand": "厂家A"},
    )

    assert result["display_name"] == "棉纱"
    assert result["display_specification"] == "C32/2"
    assert result["supplier"] == "厂家A"


def test_yarn_display_fields_fall_back_to_master_values_without_order_card():
    result = ScheduleService._yarn_display_fields(
        {"material_code": "Y002", "material_name": "Y002", "specification": ""}, None
    )

    assert result["display_name"] == "Y002"
    assert result["display_specification"] == ""
    assert result["supplier"] == ""
