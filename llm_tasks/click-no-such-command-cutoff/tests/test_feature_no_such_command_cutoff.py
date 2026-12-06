import pytest
import click.exceptions


def test_no_such_command_default_cutoff():
    exc = click.exceptions.NoSuchCommand(
        "stat",
        possibilities=["stage", "start", "status"],
        cutoff=0.6,
    )
    assert exc.cutoff == 0.6
    assert exc.possibilities == ["start", "status", "stage"]
    msg = exc.format_message()
    assert "(Did you mean one of:" in msg


def test_no_such_command_strict_cutoff():
    exc = click.exceptions.NoSuchCommand(
        "stat",
        possibilities=["stage", "start", "status"],
        cutoff=0.85,
    )
    assert exc.cutoff == 0.85
    assert exc.possibilities == ["start"]
    msg = exc.format_message()
    assert "Did you mean 'start'?" in msg


def test_no_such_command_cutoff_no_matches():
    exc = click.exceptions.NoSuchCommand(
        "stat",
        possibilities=["stage", "start", "status"],
        cutoff=0.95,
    )
    assert exc.cutoff == 0.95
    assert exc.possibilities == []
    assert exc.format_message() == "No such command 'stat'."


@pytest.mark.parametrize("invalid_cutoff", [-0.5, -0.01, 1.01, 2.0])
def test_no_such_command_invalid_cutoff(invalid_cutoff):
    with pytest.raises(ValueError, match=r"cutoff must be in \[0\.0, 1\.0\]"):
        click.exceptions.NoSuchCommand("cmd", cutoff=invalid_cutoff)


def test_no_such_command_cutoff_without_possibilities():
    exc = click.exceptions.NoSuchCommand("deploy", possibilities=None, cutoff=0.75)
    assert exc.cutoff == 0.75
    assert exc.possibilities is None


def test_no_such_command_boundary_cutoffs():
    exc_zero = click.exceptions.NoSuchCommand("cmd", cutoff=0.0)
    assert exc_zero.cutoff == 0.0

    exc_one = click.exceptions.NoSuchCommand("cmd", cutoff=1.0)
    assert exc_one.cutoff == 1.0
