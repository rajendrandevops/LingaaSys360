"""Run full-stack checks only inside the existing guarded disposable PG lifecycle."""

from verify_phase4b_postgres import main

if __name__ == "__main__":
    try:
        raise SystemExit(main(phase4d=True))
    except Exception as error:
        raise SystemExit(
            f"Phase 4D verification failed ({type(error).__name__}); fixture details withheld"
        ) from None
