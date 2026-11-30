import numpy as np
import polyscope as ps

def visualize(point_map, img):

    axis_nodes = np.array(
        [
            [0,0,0],
            [1,0,0],
            [0,1,0],
            [0,0,1],
        ]
    )

    axis_edges = np.array(
        [
            [0,1],
            [0,2],
            [0,3],
        ]
    )

    ps.set_navigation_style("first_person")
    ps.set_up_dir("neg_y_up")
    ps.init()
    ps.set_ground_plane_mode("none")   # disable ground plane

    ps.register_point_cloud(
        name = "cam",
        points = np.array([[0,0,0]]),
        enabled = True,
        radius = 0.0001,
        point_render_mode = "sphere",
        transparency = 1.0,
    )

    ps.register_curve_network(
        name = "axis",
        nodes = axis_nodes,
        edges = axis_edges,
        enabled = True,
        radius = 0.00007,
    )

    ps.register_point_cloud(
        name = "pts",
        points = point_map.reshape(-1,3),
        enabled = True,
        radius = 0.0005,
        point_render_mode = "quad",
        transparency = 1.0,
    ).add_color_quantity(
        name="rgb",
        values=img.reshape(-1,3),
        enabled=True,
    )
    ps.show()