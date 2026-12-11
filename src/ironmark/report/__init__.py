"""The vehicle report: read the car into a snapshot, judge it, render a Tufte-style page.

    >>> from ironmark import connect
    >>> from ironmark.report import collect, render_report
    >>> with connect() as car:  # doctest: +SKIP
    ...     snapshot = collect(car)
    >>> html = render_report(snapshot)  # doctest: +SKIP

Design: docs/design/report-ui.md.
"""

from ironmark.report.assess import Assessment, assess
from ironmark.report.collect import SCHEMA, Snapshot, collect
from ironmark.report.render import render_report

__all__ = ["SCHEMA", "Assessment", "Snapshot", "assess", "collect", "render_report"]
