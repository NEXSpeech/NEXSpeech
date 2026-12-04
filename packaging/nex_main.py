"""PyInstaller entry script for the NEX desktop app (see packaging/nex.spec)."""
import multiprocessing

if __name__ == "__main__":
    # First: model loading creates a multiprocessing lock (likely tqdm's), and multiprocessing then starts its
    # resource tracker by re-running this executable with "-c from multiprocessing.resource_tracker import main".
    # In a frozen app, freeze_support() (patched by PyInstaller's runtime hook) runs that helper and exits instead
    # of starting NEX (without it, NEX's argparse rejects those arguments and the tracker dies).
    multiprocessing.freeze_support()

    from nex.desktop import main
    main()
