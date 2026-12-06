import pytest
import click
from click.testing import CliRunner


def test_help_option_sections_validation():
    with pytest.raises(ValueError, match="At least one section must be specified."):
        click.help_option(sections=[])

    with pytest.raises(
        ValueError,
        match=r"Unknown help section 'invalid'\. Valid sections are: 'commands', 'epilog', 'help_text', 'options', 'usage'\.",
    ):
        click.help_option(sections=["usage", "invalid"])


def test_help_option_sections_usage_only():
    runner = CliRunner()

    @click.command(add_help_option=False)
    @click.help_option("--help", sections="usage")
    @click.option("--name", help="Your name.")
    def cli(name):
        """A sample command."""
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output
    assert "Options:" not in result.output
    assert "A sample command" not in result.output


def test_help_option_sections_options_only():
    runner = CliRunner()

    @click.command(add_help_option=False)
    @click.help_option("--help", sections=["options"])
    @click.option("--name", help="Your name.")
    def cli(name):
        """A sample command."""
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" not in result.output
    assert "A sample command" not in result.output
    assert "Options:" in result.output
    assert "--name" in result.output


def test_help_option_sections_group_commands_only():
    runner = CliRunner()

    @click.group(add_help_option=False)
    @click.help_option("--help", sections=["commands"])
    def cli():
        """Group description."""
        pass

    @cli.command()
    def sub():
        """Subcommand description."""
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" not in result.output
    assert "Group description" not in result.output
    assert "Commands:" in result.output
    assert "sub" in result.output
    assert "Subcommand description" in result.output
    assert "Options:" not in result.output


def test_help_option_sections_epilog_and_help_text():
    runner = CliRunner()

    @click.command(add_help_option=False, epilog="This is the epilog.")
    @click.help_option("--help", sections=["help_text", "epilog"])
    def cli():
        """This is help text."""
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" not in result.output
    assert "Options:" not in result.output
    assert "This is help text." in result.output
    assert "This is the epilog." in result.output


def test_help_option_sections_none_explicit():
    runner = CliRunner()

    @click.command(add_help_option=False)
    @click.help_option("--help", sections=None)
    @click.option("--flag", is_flag=True, help="A flag.")
    def cli(flag):
        """Default help command."""
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output
    assert "Default help command." in result.output
    assert "Options:" in result.output
    assert "--flag" in result.output
