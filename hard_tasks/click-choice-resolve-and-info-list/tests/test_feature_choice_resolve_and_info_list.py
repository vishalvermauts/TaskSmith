import click
import pytest


def test_choice_resolve_case_sensitive():
    choice = click.Choice(["apple", "Banana", "CHERRY"], case_sensitive=True)
    assert choice.resolve_choice("apple") == "apple"
    assert choice.resolve_choice("Banana") == "Banana"
    assert choice.resolve_choice("CHERRY") == "CHERRY"
    assert choice.resolve_choice("banana") is None
    assert choice.resolve_choice("cherry") is None
    assert choice.resolve_choice("nonexistent") is None
    assert choice.resolve_choice(None) is None


def test_choice_resolve_case_insensitive():
    choice = click.Choice(["apple", "Banana", "CHERRY"], case_sensitive=False)
    assert choice.resolve_choice("apple") == "apple"
    assert choice.resolve_choice("APPLE") == "apple"
    assert choice.resolve_choice("banana") == "Banana"
    assert choice.resolve_choice("BANANA") == "Banana"
    assert choice.resolve_choice("cherry") == "CHERRY"
    assert choice.resolve_choice("Cherry") == "CHERRY"
    assert choice.resolve_choice("unknown") is None
    assert choice.resolve_choice(None) is None


def test_choice_resolve_non_string():
    choice = click.Choice([1, 2, 3], case_sensitive=True)
    assert choice.resolve_choice(1) == 1
    assert choice.resolve_choice("1") == 1
    assert choice.resolve_choice(4) is None


def test_choice_to_info_dict_returns_list():
    choice_tuple = click.Choice(("a", "b", "c"))
    info = choice_tuple.to_info_dict()
    assert type(info["choices"]) is list
    assert info["choices"] == ["a", "b", "c"]
    assert info["case_sensitive"] is True
    assert info["param_type"] == "Choice"
