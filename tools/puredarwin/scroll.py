"""Check the disposable profile's half-width scroller on one 640 × 360 output."""


COLUMNS = (0, 2, 1)


def expect(frame, epoch, serial, order, offset, focus, workspace=1, *, rejected=False):
    # Surface 2 enters immediately after the initially focused surface 0.
    # Two 308-pixel columns fit between the three 8-pixel gaps.
    expected = {index: (8 + 316 * (slot - offset), 8, 308, 344)
                for slot, index in enumerate(order)}
    # The first workspace stays occupied even when its columns are hidden.
    indicators = {0: 4, 1: 0, 2: 0}
    indicators[workspace - 1] |= 1
    actual = frame(epoch, serial, len(order), indicators=indicators, rejected=rejected)
    if actual != (expected, focus):
        raise ValueError(f"expected {expected} with focus {focus}, got {actual}")


def scroll_right(press, frame):
    expect(frame, 1, 1, (0, 1), 0, 0)
    press("3")
    expect(frame, 1, 2, COLUMNS, 0, 2)
    press("meta_l", "l")
    expect(frame, 1, 3, COLUMNS, 1, 1)


def check_scroll(press, click, frame):
    scroll_right(press, frame)
    # The same screen position now belongs to a different surface.
    click(162, 180)
    expect(frame, 1, 4, COLUMNS, 1, 2)
    press("meta_l", "h")
    expect(frame, 1, 5, COLUMNS, 0, 0)
    click(478, 180)
    expect(frame, 1, 6, COLUMNS, 0, 2)
    press("meta_l", "l")
    expect(frame, 1, 7, COLUMNS, 1, 1)
    press("r")
    expect(frame, 2, 2, COLUMNS, 1, 1)
    press("meta_l", "h")
    expect(frame, 2, 3, COLUMNS, 1, 2)
    press("meta_l", "h")
    expect(frame, 2, 4, COLUMNS, 0, 0)
    print("PASS  Three columns, scrolling in both directions and restored focus", flush=True)


def check_workspaces(press, click, frame):
    scroll_right(press, frame)
    press("meta_l", "2")
    expect(frame, 1, 4, (), 0, None, 2)
    press("meta_l", "3")
    expect(frame, 1, 5, (), 0, None, 3)
    press("meta_l", "1")
    expect(frame, 1, 6, COLUMNS, 1, 1)
    press("meta_l", "2")
    expect(frame, 1, 7, (), 0, None, 2)
    press("r")
    expect(frame, 2, 2, (), 0, None, 2)
    press("meta_l", "1")
    expect(frame, 2, 3, COLUMNS, 1, 1)
    press("meta_l", "h")
    expect(frame, 2, 4, COLUMNS, 1, 2)
    press("meta_l", "h")
    expect(frame, 2, 5, COLUMNS, 0, 0)
    click(478, 180)
    expect(frame, 2, 6, COLUMNS, 0, 2)
    print("PASS  Empty workspaces, restart, restored scroll and focus", flush=True)


def reject_scroll(press, frame):
    expect(frame, 1, 1, (0, 1), 0, 0)
    press("3")
    expect(frame, 1, 2, COLUMNS, 0, 2)
    press("meta_l", "l")
    expect(frame, 1, 3, COLUMNS, 0, 2, rejected=True)


def check_rejected_restart(press, click, frame):
    reject_scroll(press, frame)
    press("r")
    expect(frame, 2, 2, COLUMNS, 0, 2)
    press("meta_l", "l")
    expect(frame, 2, 3, COLUMNS, 1, 1)
    print("PASS  Rejected scroll omitted from the replacement checkpoint", flush=True)


def check_rejection(press, click, frame):
    reject_scroll(press, frame)
    press("meta_l", "l")
    expect(frame, 1, 4, COLUMNS, 1, 1)
    press("r")
    expect(frame, 2, 2, COLUMNS, 1, 1)
    click(162, 180)
    expect(frame, 2, 3, COLUMNS, 1, 2)
    print("PASS  Invalid projection refused, previous frame retained, retry committed", flush=True)
