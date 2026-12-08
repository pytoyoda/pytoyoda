"""Additional tests for pytoyoda.utils.models."""

from typing import Annotated, Optional, Union

import pytest
from pydantic import BaseModel

from pytoyoda.utils.models import (
    CustomAPIBaseModel,
    CustomEndpointBaseModel,
    Distance,
    Temperature,
    _list_item_model,
    _unwrap_optional,
    make_invalid_items_to_none,
)


class Item(BaseModel):
    """Plain item model."""

    n: int


class Wrapper(CustomEndpointBaseModel):
    """Model with a tolerant list and scalar field."""

    items: list[Item] | None = None
    count: int | None = None
    _private: int = 0


def test_unwrap_optional_variants():
    assert _unwrap_optional(int | None) is int
    assert _unwrap_optional(Optional[int]) is int
    assert _unwrap_optional(Union[int, str]) == Union[int, str]  # noqa: UP007
    assert _unwrap_optional(int) is int


def test_list_item_model_variants():
    assert _list_item_model(list[Item] | None) is Item
    assert _list_item_model(int) is None  # not a list
    assert _list_item_model(list) is None  # bare list, no args
    assert _list_item_model(list[int]) is None  # item is not a BaseModel
    assert _list_item_model(list[Item | None]) is None  # item is not a plain type
    assert _list_item_model(list[Item, Item]) is None  # wrong arity


def test_invalid_scalar_becomes_none():
    assert Wrapper(count="abc").count is None
    assert Wrapper(count="3").count == 3


def test_pre_annotated_field_keeps_metadata_and_gets_validator():
    """An already Annotated field keeps its metadata and is still validated."""

    class AnnotatedField(CustomEndpointBaseModel):
        value: Annotated[int, "meta"] = 0

    assert "meta" in AnnotatedField.model_fields["value"].metadata
    assert AnnotatedField(value="3").value == 3
    assert AnnotatedField(value="abc").value is None


def test_private_attributes_are_skipped():
    assert "_private" not in Wrapper.model_fields


def test_list_drops_only_invalid_items():
    wrapper = Wrapper(items=[{"n": 1}, {"n": "bad"}, Item(n=3), 42, {"n": 4}])

    assert [i.n for i in wrapper.items] == [1, 3, 4]


def test_list_field_non_list_becomes_none():
    assert Wrapper(items="nope").items is None
    assert Wrapper(items=None).items is None


def test_make_invalid_items_handler_failure_returns_none():
    validator = make_invalid_items_to_none(Item)

    def failing_handler(_value):
        from pydantic import ValidationError  # noqa: PLC0415

        raise ValidationError.from_exception_data("x", [])

    assert validator([{"n": 1}], failing_handler) is None


def test_custom_api_base_model_repr_lists_properties():
    class Api(CustomAPIBaseModel[dict]):
        @property
        def foo(self) -> int:
            return 1

        @property
        def bar(self) -> str:
            return "x"

    model = Api(data={"raw": True})

    assert model._data == {"raw": True}
    assert repr(model) == "foo=1 bar=x"


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (Temperature(value=21.5, unit="C"), "21.5C"),
        (Distance(value=10.0, unit="km"), "10.0 km"),
    ],
)
def test_unit_models_str(model, expected):
    assert str(model) == expected
