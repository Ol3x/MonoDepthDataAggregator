"""Open the project's all-dataset curation and visualization GUI."""

import sys

from ds_utils.browse import launch_gui, main as browse_main


if __name__ == "__main__":
    if sys.argv[1:]:
        browse_main()
    else:
        launch_gui()
