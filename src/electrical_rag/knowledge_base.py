from __future__ import annotations

import json
import re
import shutil
import uuid
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

from .image_index import image_features, image_similarity
from .models import AttributeDefinition, CircuitDefinition, ComponentSample


class KnowledgeBase:
    def __init__(
        self,
        circuits: dict[str, CircuitDefinition],
        components: list[ComponentSample] | None = None,
        root_dir: str | Path | None = None,
    ) -> None:
        self.circuits = circuits
        self.components = components or []
        self.root_dir = Path(root_dir).resolve() if root_dir else None

    @classmethod
    def from_xlsx(cls, path: str | Path) -> "KnowledgeBase":
        workbook = load_workbook(path, read_only=True, data_only=True)
        attribute_sheet = workbook["2、回路属性"]
        value_sheet = workbook["3、回路属性对应的属性值"]

        values: dict[tuple[str, str], list[str]] = defaultdict(list)
        for circuit, code, _label, value in value_sheet.iter_rows(
            min_row=2, values_only=True
        ):
            if circuit and code and value is not None:
                text = str(value).strip()
                if text and text not in values[(str(circuit), str(code))]:
                    values[(str(circuit), str(code))].append(text)

        circuits: dict[str, CircuitDefinition] = {}
        for circuit, code, label in attribute_sheet.iter_rows(
            min_row=2, values_only=True
        ):
            if not circuit or not code or not label:
                continue
            circuit_name = str(circuit).strip()
            definition = circuits.setdefault(
                circuit_name, CircuitDefinition(name=circuit_name)
            )
            definition.attributes.append(
                AttributeDefinition(
                    code=str(code).strip(),
                    label=str(label).strip(),
                    allowed_values=values.get(
                        (circuit_name, str(code).strip()), []
                    ),
                )
            )
        return cls(circuits)

    @classmethod
    def load(cls, path: str | Path) -> "KnowledgeBase":
        source = Path(path).resolve()
        raw = json.loads(source.read_text(encoding="utf-8"))
        circuits = {}
        for item in raw["circuits"]:
            circuits[item["name"]] = CircuitDefinition(
                name=item["name"],
                attributes=[
                    AttributeDefinition(**attribute)
                    for attribute in item["attributes"]
                ],
            )
        components = [
            ComponentSample(**item) for item in raw.get("components", [])
        ]
        return cls(circuits, components=components, root_dir=source.parent)

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 2,
            "circuits": [
                {
                    "name": circuit.name,
                    "attributes": [
                        {
                            "code": attribute.code,
                            "label": attribute.label,
                            "allowed_values": attribute.allowed_values,
                        }
                        for attribute in circuit.attributes
                    ],
                }
                for circuit in self.circuits.values()
            ],
            "components": [
                {
                    "id": component.id,
                    "label": component.label,
                    "image_path": component.image_path,
                    "component_type": component.component_type,
                    "model": component.model,
                    "definition": component.definition,
                    "standards": component.standards,
                    "aliases": component.aliases,
                    "circuit_types": component.circuit_types,
                    "notes": component.notes,
                    "source": component.source,
                    "dhash": component.dhash,
                    "color_histogram": component.color_histogram,
                }
                for component in self.components
            ],
        }
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.root_dir = target.parent.resolve()

    def get(self, circuit_type: str) -> CircuitDefinition:
        return self.circuits[circuit_type]

    def circuit_names(self) -> list[str]:
        return list(self.circuits)

    def retrieve_types(self, query: str, limit: int = 8) -> list[str]:
        query_tokens = set(_tokens(query))
        scored: list[tuple[float, str]] = []
        for name in self.circuits:
            score = len(query_tokens & set(_tokens(name)))
            if name in query:
                score += 10
            score += _domain_type_bonus(name, query)
            scored.append((score, name))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [name for _score, name in scored[:limit]]

    def add_component(
        self,
        image: str | Path,
        label: str,
        component_type: str = "",
        model: str = "",
        definition: str = "",
        standards: list[str] | None = None,
        aliases: list[str] | None = None,
        circuit_types: list[str] | None = None,
        notes: str = "",
        source: str = "",
        component_id: str | None = None,
    ) -> ComponentSample:
        if self.root_dir is None:
            raise ValueError(
                "Save or load the knowledge base before adding component images."
            )
        source_path = Path(image)
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        component_id = component_id or uuid.uuid4().hex[:16]
        extension = source_path.suffix.lower() or ".png"
        asset_dir = self.root_dir / "assets" / "components"
        asset_dir.mkdir(parents=True, exist_ok=True)
        target = asset_dir / f"{component_id}{extension}"
        shutil.copy2(source_path, target)
        dhash, histogram = image_features(target)
        sample = ComponentSample(
            id=component_id,
            label=label.strip(),
            image_path=target.relative_to(self.root_dir).as_posix(),
            component_type=component_type.strip(),
            model=model.strip(),
            definition=definition.strip(),
            standards=_clean_list(standards),
            aliases=_clean_list(aliases),
            circuit_types=_clean_list(circuit_types),
            notes=notes.strip(),
            source=source.strip(),
            dhash=dhash,
            color_histogram=histogram,
        )
        self.components.append(sample)
        return sample

    def component_image_path(self, sample: ComponentSample) -> Path:
        path = Path(sample.image_path)
        if path.is_absolute():
            return path
        if self.root_dir is None:
            raise ValueError("Knowledge-base root directory is unknown.")
        return (self.root_dir / path).resolve()

    def search_components(
        self,
        query: str = "",
        circuit_type: str = "",
        image: str | Path | None = None,
        limit: int = 6,
    ) -> list[tuple[float, ComponentSample]]:
        query_tokens = set(_tokens(query))
        query_features = image_features(image) if image else None
        scored: list[tuple[float, ComponentSample]] = []
        for sample in self.components:
            searchable = " ".join(
                [
                    sample.label,
                    sample.component_type,
                    sample.model,
                    sample.definition,
                    *sample.standards,
                    *sample.aliases,
                    *sample.circuit_types,
                    sample.notes,
                ]
            )
            score = float(len(query_tokens & set(_tokens(searchable))))
            if sample.label and sample.label.lower() in query.lower():
                score += 8
            if sample.model and sample.model.lower() in query.lower():
                score += 10
            if circuit_type and circuit_type in sample.circuit_types:
                score += 4
            if query_features:
                score += 12 * image_similarity(
                    query_features[0],
                    query_features[1],
                    sample.dhash,
                    sample.color_histogram,
                )
            if score > 0 or not query_tokens:
                scored.append((score, sample))
        scored.sort(key=lambda item: (-item[0], item[1].label, item[1].id))
        return scored[:limit]


def _clean_list(values: list[str] | None) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values or [] if value.strip()))


def _tokens(text: str) -> list[str]:
    lowered = text.lower()
    latin = re.findall(r"[a-z0-9]+", lowered)
    chinese = [
        lowered[index : index + 2]
        for index in range(max(0, len(lowered) - 1))
        if "\u4e00" <= lowered[index] <= "\u9fff"
    ]
    return latin + chinese


def _domain_type_bonus(name: str, query: str) -> float:
    rules = {
        "双电源回路": ("双电源", "常用电源", "备用电源", "asco", "ats"),
        "柜原理": ("控制电源", "柜内", "plc24v", "24v控制电源"),
        "计量回路": ("计量", "电流输入", "电压输入", "多功能表"),
        "PT回路": ("pt", "电压互感器"),
        "电容回路": ("电容", "补偿"),
        "变频回路": ("变频", "vfd"),
    }
    return float(sum(3 for keyword in rules.get(name, ()) if keyword in query.lower()))
