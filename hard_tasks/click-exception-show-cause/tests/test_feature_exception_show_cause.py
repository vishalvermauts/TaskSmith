import io
import click
import pytest


def test_click_exception_show_cause_disabled():
    out = io.StringIO()
    exc = click.ClickException("operation failed")
    exc.__cause__ = ValueError("bad value")
    exc.show(file=out, show_cause=False)
    assert out.getvalue() == "Error: operation failed\n"


def test_click_exception_show_cause_enabled():
    out = io.StringIO()
    exc = click.ClickException("operation failed")
    exc.__cause__ = ValueError("bad value")
    exc.show(file=out, show_cause=True)
    assert out.getvalue() == "Error: operation failed\nCaused by: ValueError: bad value\n"


def test_click_exception_show_cause_empty_message():
    out = io.StringIO()
    exc = click.ClickException("failed")
    exc.__cause__ = RuntimeError()
    exc.show(file=out, show_cause=True)
    assert out.getvalue() == "Error: failed\nCaused by: RuntimeError\n"


@pytest.mark.parametrize("invalid", ["true", 1, None, [], 0])
def test_click_exception_show_cause_type_error(invalid):
    exc = click.ClickException("failed")
    with pytest.raises(TypeError, match="'show_cause' must be a bool"):
        exc.show(show_cause=invalid)


def test_click_exception_show_cause_suppress_context():
    out = io.StringIO()
    try:
        try:
            raise ValueError("original error")
        except ValueError:
            raise click.ClickException("suppressed") from None
    except click.ClickException as exc:
        exc.show(file=out, show_cause=True)
    assert out.getvalue() == "Error: suppressed\n"


def test_click_exception_show_cause_chain_ordering():
    out = io.StringIO()
    root = click.ClickException("root click failure")
    intermediate = RuntimeError("intermediate error")
    intermediate.__cause__ = root
    top = click.ClickException("top level error")
    top.__cause__ = intermediate

    top.show(file=out, show_cause=True)
    expected = (
        "Error: top level error\n"
        "Caused by: RuntimeError: intermediate error\n"
        "Caused by: ClickException: root click failure\n"
    )
    assert out.getvalue() == expected


def test_click_exception_show_cause_cycle_detection():
    out = io.StringIO()
    e1 = click.ClickException("e1")
    e2 = click.ClickException("e2")
    e1.__cause__ = e2
    e2.__cause__ = e1

    e1.show(file=out, show_cause=True)
    assert out.getvalue() == "Error: e1\nCaused by: ClickException: e2\n"


def test_usage_error_show_cause_enabled_with_context():
    out = io.StringIO()
    cmd = click.Command("deploy")
    ctx = click.Context(cmd, info_name="deploy")
    err = click.UsageError("invalid target environment", ctx=ctx)
    err.__cause__ = KeyError("env")
    err.show(file=out, show_cause=True)
    output = out.getvalue()
    assert "Usage: deploy [OPTIONS]" in output
    assert "Error: invalid target environment" in output
    assert "Caused by: KeyError: 'env'" in output


def test_usage_error_show_cause_disabled():
    out = io.StringIO()
    cmd = click.Command("deploy")
    ctx = click.Context(cmd, info_name="deploy")
    err = click.UsageError("invalid target environment", ctx=ctx)
    err.__cause__ = KeyError("env")
    err.show(file=out, show_cause=False)
    output = out.getvalue()
    assert "Usage: deploy [OPTIONS]" in output
    assert "Error: invalid target environment" in output
    assert "Caused by:" not in output


@pytest.mark.parametrize("invalid", ["true", 1, None, [], 0])
def test_usage_error_show_cause_type_error(invalid):
    err = click.UsageError("failed")
    with pytest.raises(TypeError, match="'show_cause' must be a bool"):
        err.show(show_cause=invalid)


def test_click_exception_show_cause_implicit_context():
    out = io.StringIO()
    try:
        try:
            raise ValueError("context error")
        except ValueError:
            raise click.ClickException("re-raised")
    except click.ClickException as exc:
        exc.show(file=out, show_cause=True)
    assert out.getvalue() == "Error: re-raised\nCaused by: ValueError: context error\n"
