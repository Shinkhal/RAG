"""Tests for admin CSV export helpers."""

from app.api.routes.admin import _csv_cell, _csv_response


def test_csv_cell_neutralises_spreadsheet_formulas() -> None:
    assert _csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert _csv_cell("+1") == "'+1"
    assert _csv_cell("-1") == "'-1"
    assert _csv_cell("@cmd") == "'@cmd"


def test_csv_cell_leaves_plain_values_untouched() -> None:
    assert _csv_cell(None) == ""
    assert _csv_cell(True) == "True"
    assert _csv_cell("normal value") == "normal value"


def test_csv_response_sets_download_headers() -> None:
    response = _csv_response("users.csv", ["id", "email"], [["1", "a@example.com"]])

    assert response.media_type == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="users.csv"'
    assert response.headers["cache-control"] == "no-store"
    assert response.body.decode() == "id,email\r\n1,a@example.com\r\n"
