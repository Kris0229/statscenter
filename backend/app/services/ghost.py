"""Ghost players (SPEC §2): game rows with no roster, shown only as "Ghost #n"."""

# A Ghost pitcher never carries any of these (DB: ck_pitching_lines_ghost_no_decision).
GHOST_FORBIDDEN_DECISIONS = (
    "is_win", "is_loss", "is_save", "is_hold", "is_blown_save", "is_save_opportunity",
)


def ghost_label(n: int) -> str:
    """The only place a Ghost's display name is built."""
    return f"Ghost #{n}"
