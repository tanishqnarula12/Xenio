import csv
import io


def load_rows(csv_text):
    return list(csv.DictReader(io.StringIO(csv_text)))
