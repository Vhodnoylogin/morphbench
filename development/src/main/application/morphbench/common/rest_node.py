"""Block-addressed rest transforms for mesh-only attachments."""
from typing import NamedTuple

import numpy as np

from .file_visibility import NifSceneGraph
from .frames import nif_matrix


class MeshRestNode(NamedTuple):
    name: str
    parents: tuple[int, ...]
    local: np.ndarray | None
    world: np.ndarray | None


def _mesh_rest_nodes(nif, pynifly, graph: NifSceneGraph) -> dict[int, MeshRestNode]:
    """Read authored transforms by block, composing WORLD only along a unique root path."""
    nodes: dict[int, MeshRestNode] = {}
    for block, entry in graph.nodes.items():
        try:
            node = nif.read_node(id=block)
            if not isinstance(node, pynifly.NiNode) or node.id != block:
                continue
        except Exception:                   # optional PyNifly metadata
            continue
        local = None
        try:
            matrix = nif_matrix(node.transform)
            if np.isfinite(matrix).all():
                local = matrix
        except Exception:                   # a missing transform does not erase the node
            pass
        nodes[block] = MeshRestNode(entry["name"], tuple(sorted(graph.parents.get(block, ()))),
                                    local, None)
    root = graph.root
    if graph.issues or root not in nodes or nodes[root].local is None or nodes[root].parents:
        return nodes
    children: dict[int, list[int]] = {}
    for block, node in nodes.items():
        if len(node.parents) == 1 and node.local is not None:
            children.setdefault(node.parents[0], []).append(block)
    nodes[root] = nodes[root]._replace(world=nodes[root].local)
    pending = [root]
    with np.errstate(over="ignore", invalid="ignore"):
        while pending:
            block = pending.pop()
            world = nodes[block].world
            for child in children.get(block, ()):
                composed = world @ nodes[child].local
                if np.isfinite(composed).all():
                    nodes[child] = nodes[child]._replace(world=composed)
                    pending.append(child)
    return nodes
