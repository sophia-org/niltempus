"""Check the disposable profile's half-width scroller on one 640 × 360 output."""


def check_scroll(press, click, frame):
    def expect(epoch, serial, order, offset, focus):
        # Surface 2 enters immediately after the initially focused surface 0.
        # Two 308-pixel columns fit between the three 8-pixel gaps.
        expected = {index: (8 + 316 * (slot - offset), 8, 308, 344)
                    for slot, index in enumerate(order)}
        actual = frame(epoch, serial, len(order))
        if actual != (expected, focus):
            raise ValueError(f"expected {expected} with focus {focus}, got {actual}")

    expect(1, 1, (0, 1), 0, 0)
    columns = (0, 2, 1)
    press("3")
    expect(1, 2, columns, 0, 2)
    press("meta_l", "l")
    expect(1, 3, columns, 1, 1)
    # The same screen position now belongs to a different surface.
    click(162, 180)
    expect(1, 4, columns, 1, 2)
    press("meta_l", "h")
    expect(1, 5, columns, 0, 0)
    click(478, 180)
    expect(1, 6, columns, 0, 2)
    press("meta_l", "l")
    expect(1, 7, columns, 1, 1)
    press("r")
    expect(2, 2, columns, 1, 1)
    press("meta_l", "h")
    expect(2, 3, columns, 1, 2)
    press("meta_l", "h")
    expect(2, 4, columns, 0, 0)
    print("PASS  Three columns, scrolling in both directions and restored focus", flush=True)
