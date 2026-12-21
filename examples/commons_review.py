"""Check fictional Commons sources in a temporary directory."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from ghostco_review import IncompleteReview, SourceReview
from harness_agent.places.commons import CommonsSpace


def main():
    order = ("sales", "case/order.md")
    stock = ("stock", "case/stock.txt")
    author = {"sender_id": "demo", "sender_name": "Demo"}
    with TemporaryDirectory() as temp, closing(CommonsSpace(Path(temp) / "commons")) as space:
        space.write_file(order[1], "Order: 2 notebooks", **author)
        space.write_file(stock[1], "Available: 5", **author)
        review = SourceReview(space, [order, stock])
        try:
            review.require_current()
        except IncompleteReview as exc:
            if exc.unread != (1, 2) or exc.changed or exc.unavailable:
                raise
            print("Blocked: unread sources", exc.unread)
        else:
            raise RuntimeError("Unread sources passed the check")

        order_text = review.read(*order)
        review.read(*stock)
        print("Read both sources")
        previous_sha = space.read_file(stock[1])["sha256"]
        space.write_file(stock[1], "Available: 3", expected_sha=previous_sha, **author)
        print("Revised source 2")
        try:
            review.require_current()
        except IncompleteReview as exc:
            if exc.changed != (2,) or exc.unavailable or exc.unread:
                raise
            print("Blocked: changed sources", exc.changed)
        else:
            raise RuntimeError("A changed source passed the check")

        stock_text = review.read(*stock)
        if review.require_current() != (order_text, stock_text):
            raise RuntimeError("Unexpected source contents or order")
        print("Re-read source 2. Both sources are current.")


if __name__ == "__main__":
    main()
