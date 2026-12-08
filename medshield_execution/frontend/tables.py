"""Small read-only tables rendered without Streamlit's Pandas/Arrow marshaller."""
from html import escape

import streamlit as st


def html_table(columns, rows):
    def cell(value):
        return escape("—" if value is None else str(value))

    header = "".join(f'<th scope="col">{cell(column)}</th>' for column in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return (
        '<div class="ms-table-wrap"><table class="ms-table">'
        f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def show_table(columns, rows):
    st.html(html_table(tuple(columns), rows))


def show_dicts(rows):
    if rows:
        columns = tuple(rows[0])
        show_table(columns, ([row.get(key) for key in columns] for row in rows))
