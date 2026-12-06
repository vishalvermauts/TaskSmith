import pytest
import click


def test_invoke_return_context_false_command():
    @click.command()
    def simple_cmd():
        return "success"

    ctx = click.Context(click.Command("parent"))
    result = ctx.invoke(simple_cmd, return_context=False)
    assert result == "success"


def test_invoke_return_context_false_callable():
    def func(x, y):
        return x * y

    ctx = click.Context(click.Command("parent"))
    result = ctx.invoke(func, 6, 7, return_context=False)
    assert result == 42


def test_invoke_return_context_true_command():
    @click.command()
    @click.argument("name")
    @click.option("--count", default=1, type=int)
    def greet(name, count):
        return f"{name} " * count

    ctx = click.Context(click.Command("parent"))
    result, sub_ctx = ctx.invoke(greet, name="Alice", count=2, return_context=True)
    assert result == "Alice Alice "
    assert isinstance(sub_ctx, click.Context)
    assert sub_ctx.parent is ctx
    assert sub_ctx.command is greet
    assert sub_ctx.params == {"name": "Alice", "count": 2}


def test_invoke_return_context_true_command_with_defaults():
    @click.command()
    @click.option("--greeting", default="Hello")
    @click.option("--shout/--no-shout", default=False)
    def msg(greeting, shout):
        return greeting.upper() if shout else greeting

    ctx = click.Context(click.Command("parent"))
    result, sub_ctx = ctx.invoke(msg, return_context=True)
    assert result == "Hello"
    assert sub_ctx.params == {"greeting": "Hello", "shout": False}
    assert "return_context" not in sub_ctx.params


def test_invoke_return_context_true_callable():
    def add(a, b):
        return a + b

    ctx = click.Context(click.Command("parent"))
    result, invoked_ctx = ctx.invoke(add, 10, 20, return_context=True)
    assert result == 30
    assert invoked_ctx is ctx
