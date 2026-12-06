import pytest
import click.formatting


def test_measure_table_multiline():
    rows = [
        ("cmd", "First line\nSecond line is longer"),
        ("status", "OK"),
    ]
    single_widths = click.formatting.measure_table(rows, multiline=False)
    assert single_widths[0] == 6
    assert single_widths[1] > 21

    multi_widths = click.formatting.measure_table(rows, multiline=True)
    assert multi_widths == (6, 21)

    with pytest.raises(TypeError, match="'multiline' must be a boolean."):
        click.formatting.measure_table(rows, multiline=1)  # type: ignore


def test_expand_table_rows():
    rows = [
        ("run", "Start server\nin background"),
        ("stop", "Stop server"),
    ]
    padded = list(click.formatting.expand_table_rows(rows, col_count=3, multiline=False))
    assert padded == [
        ("run", "Start server\nin background", ""),
        ("stop", "Stop server", ""),
    ]

    expanded = list(click.formatting.expand_table_rows(rows, col_count=2, multiline=True))
    assert expanded == [
        ("run", "Start server"),
        ("", "in background"),
        ("stop", "Stop server"),
    ]


def test_expand_table_rows_multiple_columns_multiline():
    rows = [
        ("line1\nline2\nline3", "sub1\nsub2", "extra"),
    ]
    expanded = list(click.formatting.expand_table_rows(rows, col_count=3, multiline=True))
    assert expanded == [
        ("line1", "sub1", "extra"),
        ("line2", "sub2", ""),
        ("line3", "", ""),
    ]

    expanded_small = list(click.formatting.expand_table_rows(rows, col_count=1, multiline=True))
    assert expanded_small == [
        ("line1", "sub1", "extra"),
        ("line2", "sub2", ""),
        ("line3", "", ""),
    ]

    assert list(click.formatting.expand_table_rows([], col_count=2, multiline=True)) == []

    with pytest.raises(TypeError, match="'multiline' must be a boolean."):
        list(click.formatting.expand_table_rows(rows, col_count=2, multiline="yes"))  # type: ignore


def test_measure_table_empty_cells():
    rows = [("", "hello"), ("", "")]
    assert click.formatting.measure_table(rows, multiline=False) == (0, 5)
    assert click.formatting.measure_table(rows, multiline=True) == (0, 5)
    assert click.formatting.measure_table([("",)], multiline=False) == (0,)
    assert click.formatting.measure_table([("",)], multiline=True) == (0,)


def test_measure_table_multiline_empty_lines():
    class EmptyLinesStr(str):
        def splitlines(self, keepends: bool = False) -> list[str]:
            return []

    rows = [(EmptyLinesStr("text"),)]
    assert click.formatting.measure_table(rows, multiline=True) == (0,)


def test_expand_table_rows_empty_row_zero_columns():
    rows = [()]
    result = list(click.formatting.expand_table_rows(rows, col_count=0, multiline=True))
    assert result == [()]
    assert list(click.formatting.expand_table_rows(rows, col_count=0, multiline=False)) == [()]
