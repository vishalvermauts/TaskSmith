import click
import pytest
from click.testing import CliRunner


def make_cmd(**kw):
    @click.command()
    @click.option("--alpha", conflicts_with=kw.get("alpha_conflicts", "beta"), **kw.get("alpha_kw", {}))
    @click.option("--beta", **kw.get("beta_kw", {}))
    def cli(alpha, beta):
        click.echo(f"alpha={alpha} beta={beta}")

    return cli


def test_conflict_raises_usage_error():
    result = CliRunner().invoke(make_cmd(), ["--alpha", "1", "--beta", "2"])
    assert result.exit_code == 2
    assert "Option '--alpha' cannot be used together with '--beta'." in result.output


def test_single_options_work():
    runner = CliRunner()
    assert runner.invoke(make_cmd(), ["--alpha", "1"]).output.strip() == "alpha=1 beta=None"
    assert runner.invoke(make_cmd(), ["--beta", "2"]).output.strip() == "alpha=None beta=2"
    assert runner.invoke(make_cmd(), []).exit_code == 0


def test_declared_on_one_side_is_symmetric_and_order_follows_command_line():
    result = CliRunner().invoke(make_cmd(), ["--beta", "2", "--alpha", "1"])
    assert result.exit_code == 2
    assert "Option '--beta' cannot be used together with '--alpha'." in result.output


def test_sequence_and_string_forms_are_normalised():
    one = click.Option(["--a"], conflicts_with="b")
    many = click.Option(["--a"], conflicts_with=["b", "c"])
    none = click.Option(["--a"])
    assert one.conflicts_with == ("b",)
    assert many.conflicts_with == ("b", "c")
    assert none.conflicts_with == ()


def test_environment_value_does_not_conflict():
    cli = make_cmd(beta_kw={"envvar": "BETA_VAL"})
    result = CliRunner().invoke(cli, ["--alpha", "1"], env={"BETA_VAL": "9"})
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "alpha=1 beta=9"


def test_default_value_does_not_conflict():
    cli = make_cmd(beta_kw={"default": "dflt"})
    result = CliRunner().invoke(cli, ["--alpha", "1"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "alpha=1 beta=dflt"


def test_prompted_value_does_not_conflict():
    cli = make_cmd(beta_kw={"prompt": True})
    result = CliRunner().invoke(cli, ["--alpha", "1"], input="typed\n")
    assert result.exit_code == 0, result.output
    assert "alpha=1 beta=typed" in result.output


def test_repeated_multiple_option_counts_once():
    @click.command()
    @click.option("--alpha", multiple=True, conflicts_with="beta")
    @click.option("--beta")
    def cli(alpha, beta):
        click.echo(f"{alpha} {beta}")

    result = CliRunner().invoke(cli, ["--alpha", "1", "--alpha", "2"])
    assert result.exit_code == 0, result.output
    result = CliRunner().invoke(cli, ["--alpha", "1", "--alpha", "2", "--beta", "3"])
    assert result.exit_code == 2
    assert "Option '--alpha' cannot be used together with '--beta'." in result.output


def test_first_conflicting_pair_is_reported():
    @click.command()
    @click.option("--a", conflicts_with=["b", "c"])
    @click.option("--b")
    @click.option("--c")
    def cli(a, b, c):
        pass

    result = CliRunner().invoke(cli, ["--a", "1", "--c", "2", "--b", "3"])
    assert result.exit_code == 2
    assert "Option '--a' cannot be used together with '--c'." in result.output
    # b and c do not conflict with each other
    assert CliRunner().invoke(cli, ["--b", "1", "--c", "2"]).exit_code == 0


def test_boolean_flag_is_named_by_first_declared_opt():
    @click.command()
    @click.option("--shout/--no-shout", default=None, conflicts_with="loud")
    @click.option("--loud", is_flag=True)
    def cli(shout, loud):
        pass

    result = CliRunner().invoke(cli, ["--no-shout", "--loud"])
    assert result.exit_code == 2
    assert "Option '--shout' cannot be used together with '--loud'." in result.output


def test_unknown_name_raises_runtime_error_even_when_unused():
    @click.command()
    @click.option("--alpha", conflicts_with="nope")
    def cli(alpha):
        pass

    with pytest.raises(RuntimeError, match=r"Option '--alpha' lists unknown conflicting parameter 'nope'\."):
        cli.main(args=[], standalone_mode=False)


def test_self_conflict_raises_type_error():
    with pytest.raises(TypeError, match=r"Option 'alpha' cannot conflict with itself\."):
        click.Option(["--alpha"], conflicts_with=["beta", "alpha"])


def test_resilient_parsing_never_raises():
    cli = make_cmd()
    ctx = cli.make_context("cli", ["--alpha", "1", "--beta", "2"], resilient_parsing=True)
    assert ctx.params["alpha"] == "1"


def test_help_lists_conflicts_after_required():
    @click.command()
    @click.option("--alpha", required=True, conflicts_with=["beta", "gamma", "secret"], help="Alpha.")
    @click.option("--beta")
    @click.option("--gamma")
    @click.option("--secret", hidden=True)
    def cli(alpha, beta, gamma, secret):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[required; conflicts with: --beta, --gamma]" in result.output
    assert result.output.count("conflicts with") == 1


def test_help_with_default_and_only_declaring_side():
    @click.command()
    @click.option("--alpha", default=5, show_default=True, conflicts_with="beta")
    @click.option("--beta", help="Beta option.")
    def cli(alpha, beta):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: 5; conflicts with: --beta]" in result.output
    assert "Beta option." in result.output
    assert result.output.count("conflicts with") == 1


def test_help_omits_item_when_nothing_to_list():
    @click.command()
    @click.option("--alpha", conflicts_with=["secret"])
    @click.option("--secret", hidden=True)
    def cli(alpha, secret):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "conflicts with" not in result.output


def test_help_skips_unknown_names_without_parsing():
    @click.command()
    @click.option("--alpha", conflicts_with=["nope", "beta"])
    @click.option("--beta")
    def cli(alpha, beta):
        pass

    # get_help does not parse arguments, so the unknown name must not raise here
    text = cli.get_help(click.Context(cli))
    assert "[conflicts with: --beta]" in text


def test_info_dict_has_key_only_when_non_empty():
    with_c = click.Option(["--alpha"], conflicts_with=("beta", "gamma"))
    without = click.Option(["--alpha"], conflicts_with=None)
    assert with_c.to_info_dict()["conflicts_with"] == ["beta", "gamma"]
    assert "conflicts_with" not in without.to_info_dict()
