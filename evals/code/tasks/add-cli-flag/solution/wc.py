import argparse


def count_words(text):
    return len(text.split())


def count_lines(text):
    return len(text.splitlines())


def main(argv=None):
    parser = argparse.ArgumentParser(description="Count words in a file")
    parser.add_argument("path")
    parser.add_argument("--lines", action="store_true")
    args = parser.parse_args(argv)
    with open(args.path, encoding="utf-8") as fh:
        text = fh.read()
    print(count_lines(text) if args.lines else count_words(text))


if __name__ == "__main__":
    main()
