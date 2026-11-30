"""Open a standardized sample in an interactive Polyscope window."""

import argparse

from .preview import read_preview_arrays


def show_polyscope(archive_path):
    import polyscope as ps

    arrays = read_preview_arrays(archive_path)
    valid = arrays["geometry_valid"]
    distances = arrays["range_m"][valid]
    points = arrays["rays"][valid] * distances[:, None]
    colors = arrays["rgb"][valid]
    import tkinter as tk

    screen = tk.Tk()
    screen.withdraw()
    width = screen.winfo_screenwidth()
    height = screen.winfo_screenheight()
    screen.destroy()

    ps.init()
    ps.set_window_size(width, height)
    cloud = ps.register_point_cloud("Camera points", points)
    cloud.add_color_quantity("RGB", colors, enabled=True)
    ps.set_up_dir("neg_y_up")
    ps.set_front_dir("z_front")
    ps.reset_camera_to_home_view()
    ps.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    args = parser.parse_args()
    show_polyscope(args.archive)


if __name__ == "__main__":
    main()
