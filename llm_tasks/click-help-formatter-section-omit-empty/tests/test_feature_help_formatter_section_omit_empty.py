import pytest
import click.formatting


def test_section_omit_empty_false():
    formatter = click.formatting.HelpFormatter()
    with formatter.section("Test Section", omit_empty=False):
        pass
    output = formatter.getvalue()
    assert "Test Section:" in output


def test_section_omit_empty_true_when_empty():
    formatter = click.formatting.HelpFormatter()
    with formatter.section("Empty Section", omit_empty=True):
        pass
    assert formatter.getvalue() == ""


def test_section_omit_empty_true_with_content():
    formatter = click.formatting.HelpFormatter()
    with formatter.section("Non-Empty Section", omit_empty=True):
        formatter.write_text("Hello, world!")
    output = formatter.getvalue()
    assert "Non-Empty Section:" in output
    assert "Hello, world!" in output


def test_section_omit_empty_nested_both_empty():
    formatter = click.formatting.HelpFormatter()
    formatter.write_text("Initial preamble")
    initial_output = formatter.getvalue()

    with formatter.section("Outer Empty", omit_empty=True):
        with formatter.section("Inner Empty", omit_empty=True):
            pass

    assert formatter.getvalue() == initial_output


def test_section_omit_empty_nested_with_content():
    formatter = click.formatting.HelpFormatter()
    with formatter.section("Outer Section", omit_empty=True):
        with formatter.section("Inner Section", omit_empty=True):
            formatter.write_text("Nested content")
    output = formatter.getvalue()
    assert "Outer Section:" in output
    assert "Inner Section:" in output
    assert "Nested content" in output
