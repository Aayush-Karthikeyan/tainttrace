"""Tree-sitter adapter for the authorized Java source index."""

import hashlib
import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field

from tree_sitter import Language, Node, Parser
from tree_sitter_java import language

from tainttrace.evidence import RepositoryEvidence, SourceReference

JAVA = Language(language())
_LINE_BREAK = re.compile(rb"\r\n|\r|\n")
_UNICODE_ESCAPE = re.compile(rb"\\u+[0-9a-fA-F]{4}")
_RECORDS = {
    "class_declaration",
    "interface_declaration",
    "enum_declaration",
    "record_declaration",
    "annotation_type_declaration",
}
_IGNORED = {"line_comment", "block_comment"}
# Superclasses reviewed to declare no inheritable field or member type that could hide a name in a
# subclass. Calls inside their direct subclasses can be examined.
_REVIEWED_SUPERCLASSES = frozenset({"javax.servlet.http.HttpServlet"})


def nodes(node: Node, *, skip: set[str] | frozenset[str] = frozenset()) -> Iterator[Node]:
    pending = [node]
    while pending:
        current = pending.pop()
        if current.type not in skip:
            yield current
            pending.extend(reversed(current.named_children))


def children(node: Node | None) -> tuple[Node, ...]:
    return (
        tuple(child for child in node.named_children if child.type not in _IGNORED) if node else ()
    )


@dataclass(slots=True)
class Unit:
    path: str
    raw: bytes
    tree: Node
    starts: tuple[int, ...]
    digest: str
    package: str = ""
    imports: dict[str, set[str]] = field(default_factory=dict)
    wildcard_imports: bool = False
    static_imports: bool = False
    unsupported: bool = False

    def text(self, node: Node | None) -> str:
        return self.raw[node.start_byte : node.end_byte].decode("utf-8") if node else ""

    def location(self, offset: int) -> tuple[int, int]:
        line = bisect_right(self.starts, offset)
        return line, offset - self.starts[line - 1] + 1

    def reference(self, node: Node) -> SourceReference:
        return SourceReference(
            path=self.path,
            start_line=self.location(node.start_byte)[0],
            end_line=self.location(node.end_byte - 1)[0],
            file_sha256=self.digest,
        )


@dataclass(slots=True)
class JavaClass:
    unit: Unit
    name: str
    node: Node
    supported: bool  # Safe as a call target.
    examinable: bool  # Calls inside it can be classified.
    modifiers: frozenset[str]
    methods: list["JavaMethod"] = field(default_factory=list)
    shadowed_types: set[str] = field(default_factory=set)
    outer: "JavaClass | None" = None
    members: dict[str, "JavaClass"] = field(default_factory=dict)


@dataclass(slots=True)
class JavaMethod:
    owner: JavaClass
    name: str
    node: Node
    body: Node | None
    parameters: tuple[Node, ...]
    modifiers: frozenset[str]

    @property
    def key(self) -> tuple[str, int]:
        return self.owner.unit.path, self.node.start_byte


def _modifiers(node: Node) -> frozenset[str]:
    modifiers = next((child for child in node.named_children if child.type == "modifiers"), None)
    return (
        frozenset(child.type for child in modifiers.children if not child.is_named)
        if modifiers
        else frozenset()
    )


def read_unit(parser: Parser, path: str, raw: bytes) -> Unit:
    # Accept the same encodings and text boundaries as the evidence reader.
    RepositoryEvidence._decode(raw)
    root = parser.parse(raw).root_node
    unit = Unit(
        path=path,
        raw=raw,
        tree=root,
        starts=(0, *(m.end() for m in _LINE_BREAK.finditer(raw))),
        digest=hashlib.sha256(raw).hexdigest(),
        unsupported=root.has_error or bool(_UNICODE_ESCAPE.search(raw)),
    )
    for node in root.named_children:
        if node.type == "package_declaration":
            names = [
                child
                for child in node.named_children
                if child.type in {"identifier", "scoped_identifier"}
            ]
            if names:
                unit.package = "".join(unit.text(names[-1]).split())
        elif node.type == "import_declaration":
            tokens = {child.type for child in node.children}
            if "static" in tokens:
                unit.static_imports = True
                continue
            if "asterisk" in tokens or "*" in tokens:
                unit.wildcard_imports = True
                continue
            target = next(
                (
                    unit.text(child)
                    for child in node.named_children
                    if child.type in {"identifier", "scoped_identifier"}
                ),
                "",
            )
            target = "".join(target.split())
            if target:
                unit.imports.setdefault(target.rsplit(".", 1)[-1], set()).add(target)
    return unit


# The verdict guard imports these names, and its file does not change.
_JAVA, _read_unit = JAVA, read_unit


def _reviewed_superclass(unit: Unit, node: Node) -> str | None:
    """Return the superclass only when it is on the reviewed list and named explicitly."""
    parent = node.child_by_field_name("superclass")
    kinds = children(parent)
    if len(kinds) != 1:
        return None
    name = "".join(unit.text(kinds[0]).split())
    imported = unit.imports.get(name)
    if imported and len(imported) == 1:
        name = next(iter(imported))
    return name if name in _REVIEWED_SUPERCLASSES else None


def _index_class(unit: Unit, node: Node) -> JavaClass:
    simple = unit.text(node.child_by_field_name("name"))
    plain = node.type == "class_declaration" and not any(
        child.type in {"super_interfaces", "type_parameters"} for child in node.named_children
    )
    inherits = any(child.type == "superclass" for child in node.named_children)
    owner = JavaClass(
        unit=unit,
        name=f"{unit.package}.{simple}" if unit.package else simple,
        node=node,
        supported=plain and not inherits,
        examinable=plain and (not inherits or _reviewed_superclass(unit, node) is not None),
        modifiers=_modifiers(node),
    )
    for child in children(node.child_by_field_name("body")):
        if child.type in _RECORDS:
            owner.shadowed_types.add(unit.text(child.child_by_field_name("name")))
        if child.type == "method_declaration":
            owner.methods.append(
                JavaMethod(
                    owner=owner,
                    name=unit.text(child.child_by_field_name("name")),
                    node=child,
                    body=child.child_by_field_name("body"),
                    parameters=children(child.child_by_field_name("parameters")),
                    modifiers=_modifiers(child),
                )
            )
    return owner


def _index_members(owner: JavaClass) -> None:
    """Index member classes whose behavior is fully described by their methods.

    A field, constructor, initializer, supertype or nested type could change what a method does, so a
    member class with any of them is left out and calls to it stay unresolved.
    """
    named: dict[str, list[Node]] = {}
    for child in children(owner.node.child_by_field_name("body")):
        if child.type in _RECORDS:
            named.setdefault(owner.unit.text(child.child_by_field_name("name")), []).append(child)
    for name, found in named.items():
        node = found[0]
        if len(found) != 1 or node.type != "class_declaration":
            continue
        member = _index_class(owner.unit, node)
        body = children(node.child_by_field_name("body"))
        if (
            not member.supported
            or "abstract" in member.modifiers
            or any(item.type != "method_declaration" for item in body)
        ):
            continue
        member.name = f"{owner.name}.{name}"
        member.supported = False
        member.examinable = owner.examinable
        member.outer = owner
        member.shadowed_types |= owner.shadowed_types
        owner.members[name] = member


def index_sources(
    evidence: RepositoryEvidence,
) -> tuple[dict[str, Unit], dict[str, list[JavaClass]], dict[tuple[str, int], JavaMethod]]:
    parser = Parser(JAVA)
    units: dict[str, Unit] = {}
    classes: dict[str, list[JavaClass]] = {}
    methods: dict[tuple[str, int], JavaMethod] = {}
    for path, raw in evidence._java_source_bytes():
        unit = read_unit(parser, path, raw)
        units[path] = unit
        for node in unit.tree.named_children:
            if node.type in _RECORDS:
                owner = _index_class(unit, node)
                classes.setdefault(owner.name, []).append(owner)
                _index_members(owner)
                for item in (owner, *owner.members.values()):
                    methods.update((method.key, method) for method in item.methods)
    # A reviewed name that the snapshot itself declares is not the reviewed library class.
    if _REVIEWED_SUPERCLASSES & classes.keys():
        for owners in classes.values():
            for owner in owners:
                owner.examinable = owner.supported
                for member in owner.members.values():
                    member.examinable = owner.supported
    return units, classes, methods


def method_calls(method: JavaMethod) -> Iterator[Node]:
    if method.body is not None:
        yield from (node for node in nodes(method.body) if node.type == "method_invocation")
