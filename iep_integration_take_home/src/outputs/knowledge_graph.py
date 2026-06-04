"""Write knowledge graph nodes and edges CSVs."""

import csv
import json
from pathlib import Path
from ..models import Student, Goal


def _slugify(text: str) -> str:
    """Convert text to a URL-safe slug."""
    return text.lower().replace(" ", "-").replace(",", "").replace(";", "")


def write_knowledge_graph(students: list[Student], goals: list[Goal], output_dir: Path) -> None:
    """Write KG nodes and edges CSVs."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # Key by (source_system, district_id, source_id) to avoid cross-source collisions
    student_map = {(s.source_system, s.district_id, s.source_id): s for s in students}
    nodes = []
    edges = []
    seen_nodes = set()

    for s in students:
        # Student node — include source_system in node_id for uniqueness
        node_id = f"student:{s.source_system}:{s.district_id}:{s.source_id}"
        if node_id not in seen_nodes:
            nodes.append({
                "node_id": node_id,
                "node_type": "Student",
                "source_system": s.source_system,
                "source_id": s.source_id,
                "label": f"{s.first_name} {s.last_name}",
            })
            seen_nodes.add(node_id)

        # Staff node + edge
        if s.case_manager_email:
            staff_id = f"staff:{s.source_system}:{s.district_id}:{s.case_manager_email}"
        else:
            staff_id = f"staff:{s.source_system}:{s.district_id}:{_slugify(s.case_manager_name)}"
        if staff_id not in seen_nodes:
            nodes.append({
                "node_id": staff_id,
                "node_type": "Staff",
                "source_system": s.source_system,
                "source_id": s.case_manager_email or _slugify(s.case_manager_name),
                "label": s.case_manager_name,
            })
            seen_nodes.add(staff_id)
        edges.append({
            "from_node_id": staff_id,
            "edge_type": "CASE_MANAGER_FOR",
            "to_node_id": node_id,
            "metadata": json.dumps({}),
        })

        # Accommodation nodes + edges
        for accom in s.accommodations:
            accom_slug = _slugify(accom)
            accom_id = f"accommodation:{s.source_system}:{s.district_id}:{accom_slug}"
            if accom_id not in seen_nodes:
                nodes.append({
                    "node_id": accom_id,
                    "node_type": "Accommodation",
                    "source_system": s.source_system,
                    "source_id": accom_slug,
                    "label": accom,
                })
                seen_nodes.add(accom_id)
            edges.append({
                "from_node_id": node_id,
                "edge_type": "HAS_ACCOMMODATION",
                "to_node_id": accom_id,
                "metadata": json.dumps({}),
            })

    for g in goals:
        # Goal node
        goal_node_id = f"goal:{g.source_system}:{g.district_id}:{g.source_id}"
        if goal_node_id not in seen_nodes:
            nodes.append({
                "node_id": goal_node_id,
                "node_type": "Goal",
                "source_system": g.source_system,
                "source_id": g.source_id,
                "label": f"{g.goal_area} goal",
            })
            seen_nodes.add(goal_node_id)

        # Student → Goal edge
        student = student_map.get((g.source_system, g.district_id, g.student_source_id))
        if student:
            student_node_id = f"student:{g.source_system}:{g.district_id}:{g.student_source_id}"
            edges.append({
                "from_node_id": student_node_id,
                "edge_type": "HAS_GOAL",
                "to_node_id": goal_node_id,
                "metadata": json.dumps({}),
            })

    # Write nodes CSV
    nodes_path = output_dir / "kg_nodes.csv"
    with open(nodes_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["node_id", "node_type", "source_system", "source_id", "label"])
        writer.writeheader()
        writer.writerows(nodes)

    # Write edges CSV
    edges_path = output_dir / "kg_edges.csv"
    with open(edges_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["from_node_id", "edge_type", "to_node_id", "metadata"])
        writer.writeheader()
        writer.writerows(edges)
