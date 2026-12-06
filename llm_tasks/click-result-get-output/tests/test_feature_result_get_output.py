import pytest
import click
from click.testing import CliRunner


def test_get_output_strip_ansi_false():
    runner = CliRunner()

    @click.command()
    def cmd():
        click.echo(click.style("Hello Styled World", fg="red", bold=True), color=True)

    result = runner.invoke(cmd, color=True)
    output_with_ansi = result.get_output(strip_ansi=False)
    assert output_with_ansi == result.output
    assert "\x1b[" in output_with_ansi
    assert "Hello Styled World" in output_with_ansi


def test_get_output_strip_ansi_true():
    runner = CliRunner()

    @click.command()
    def cmd():
        click.echo(click.style("Green Alert", fg="green"), color=True)

    result = runner.invoke(cmd, color=True)
    assert "\x1b[" in result.output
    stripped = result.get_output(strip_ansi=True)
    assert stripped == "Green Alert\n"
    assert "\x1b[" not in stripped


def test_get_output_errors_handling():
    runner = CliRunner()

    @click.command()
    def cmd():
        click.echo("initial")

    result = runner.invoke(cmd)
    result.output_bytes = b"Data: \xff\xfe end\r\n"

    # Default / replace mode
    replaced = result.get_output(strip_ansi=False, errors="replace")
    assert "\ufffd" in replaced
    assert replaced == "Data: \ufffd\ufffd end\n"
    assert replaced == result.output

    # Ignore mode
    ignored = result.get_output(strip_ansi=False, errors="ignore")
    assert ignored == "Data:  end\n"

    # Strict mode
    with pytest.raises(UnicodeDecodeError):
        result.get_output(strip_ansi=False, errors="strict")


def test_get_output_combined_options():
    runner = CliRunner()

    @click.command()
    def cmd():
        click.echo("initial")

    result = runner.invoke(cmd)
    result.output_bytes = b"\x1b[34mStatus: \x1b[0mOK \x80\r\n"

    cleaned = result.get_output(strip_ansi=True, errors="ignore")
    assert cleaned == "Status: OK \n"

    with_ansi = result.get_output(strip_ansi=False, errors="ignore")
    assert with_ansi == "\x1b[34mStatus: \x1b[0mOK \n"
