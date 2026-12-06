from report.load import load_rows
from report.render import render
from report.stats import summarize


def generate(csv_text):
    return render(summarize(load_rows(csv_text)))
