"""Conservative caller-to-callee lookup for the bounded Java evidence layer."""

import re
from collections import defaultdict
from collections.abc import Iterator
from typing import Literal

from pydantic import BaseModel, ConfigDict
from tree_sitter import Node

from tainttrace.evidence import (
    EvidenceError,
    EvidenceIntegrityError,
    EvidenceLimitError,
    RepositoryEvidence,
    SourceReference,
    SourceSpan,
    java_path,
)
from tainttrace.java_syntax import (
    JavaClass,
    JavaMethod,
    Unit,
    children,
    index_sources,
    method_calls,
    nodes,
)
from tainttrace.redaction import anonymize_source

_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*")
_PRIMITIVES = {"boolean", "byte", "short", "char", "int", "long", "float", "double"}
_JAVA_LANG = set(
    "String Object Boolean Integer Long Character Float Double StringBuilder StringBuffer Math".split()
)
_STRING = "java.lang.String"
_BUILDERS = ("java.lang.StringBuilder", "java.lang.StringBuffer")
# Reviewed return types, so that a chained library call can be told apart from project code.
_LIBRARY_RETURNS = {
    **{("javax.servlet.http.Cookie", name): _STRING for name in ("getName", "getValue")},
    **{
        ("javax.servlet.http.HttpServletRequest", name): _STRING
        for name in ("getParameter", "getHeader", "getQueryString")
    },
    ("javax.servlet.http.HttpServletResponse", "getWriter"): "java.io.PrintWriter",
    **{
        (_STRING, name): _STRING
        for name in ("substring", "trim", "replace", "concat", "toLowerCase", "toUpperCase")
    },
    **{(kind, name): kind for kind in _BUILDERS for name in ("append", "replace", "reverse")},
    **{(kind, "toString"): _STRING for kind in (_STRING, *_BUILDERS)},
}
_TYPE_NODES = {
    "type_identifier",
    "scoped_type_identifier",
    "integral_type",
    "floating_point_type",
    "boolean_type",
}
_LOCAL_SCOPES = {"class_body", "class_declaration", "record_declaration", "lambda_expression"}
_UNSUPPORTED_LOCALS = {
    "catch_formal_parameter",
    "resource",
    "instanceof_expression",
    "type_pattern",
    "record_pattern",
    "spread_parameter",
}
_SIMPLE_STATEMENTS = {"expression_statement", "local_variable_declaration"}
LIBRARY_PACKAGES = ("java.", "javax.")
_MAX_CALLS = 16
_MAX_EXAMINED_CALLS = 256
Status = Literal["resolved", "ambiguous", "unresolved", "unsupported", "recursive", "limit"]
Mismatch = Literal["ambiguous", "unresolved", "unsupported"]


class CallSite(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: SourceReference
    line: int
    column: int
    method: str


class MethodTarget(BaseModel):
    model_config = ConfigDict(frozen=True)

    owner: str
    method: str
    parameter_types: tuple[str, ...]
    implementation: SourceSpan


class JavaResolution(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Status
    reason: str
    complete: bool = False
    caller: str | None = None
    call: CallSite | None = None
    alternatives: tuple[CallSite, ...] = ()
    target: MethodTarget | None = None
    calls: tuple["JavaResolution", ...] = ()
    library: bool = False


def walk_calls(result: JavaResolution, level: int) -> Iterator[tuple[JavaResolution, int]]:
    """Every call of this tree with its helper level."""
    yield result, level
    for child in result.calls:
        yield from walk_calls(child, level + 1)


CandidateKind = Literal["project", "ambiguous", "unavailable", "unsupported", "library"]


class CallCandidate(BaseModel):
    """One call seen in captured source, classified without reading its implementation."""

    model_config = ConfigDict(frozen=True)

    call: CallSite
    label: str
    kind: CandidateKind
    reason: str
    relevant: bool


class CandidateSearch(BaseModel):
    model_config = ConfigDict(frozen=True)

    candidates: tuple[CallCandidate, ...] = ()
    unread_lines: tuple[int, ...] = ()
    gap: str | None = None


def _call_site(unit: Unit, node: Node) -> CallSite:
    name = node.child_by_field_name("name")
    assert name is not None
    line, column = unit.location(name.start_byte)
    return CallSite(source=unit.reference(node), line=line, column=column, method=unit.text(name))


def _caller_node(call: Node) -> Node | None:
    parent = call.parent
    while parent is not None:
        if parent.type == "method_declaration":
            return parent
        if parent.type in _LOCAL_SCOPES or parent.type == "constructor_declaration":
            return None
        parent = parent.parent
    return None


def _contains(container: Node, node: Node) -> bool:
    return container.start_byte <= node.start_byte < container.end_byte


class Lookup:
    def __init__(self, evidence: RepositoryEvidence) -> None:
        self.evidence = evidence
        self.units, self.classes, self.methods = index_sources(evidence)
        self.remaining_calls = _MAX_CALLS

    def caller(self, unit: Unit, call: Node) -> JavaMethod | None:
        node = _caller_node(call)
        method = self.methods.get((unit.path, node.start_byte)) if node else None
        if (
            method is None
            or not method.owner.examinable
            or method.node.child_by_field_name("type_parameters")
        ):
            return None
        return method

    def is_library_call(self, call: Node, caller: JavaMethod) -> bool:
        """True only when the receiver type is known to be in a Java library package."""
        receiver = self.library_receiver(call, caller, self.variables(caller, call, erase=True))
        return receiver is not None and self.is_library_type(receiver)

    def is_library_type(self, name: str) -> bool:
        return name not in self.classes and name.startswith(LIBRARY_PACKAGES)

    def library_receiver(
        self, call: Node, caller: JavaMethod, variables: dict[str, str | None]
    ) -> str | None:
        """The receiver type with generics erased. It classifies calls and never selects a method."""
        node = call.child_by_field_name("object")
        while node is not None and node.type == "parenthesized_expression":
            inner = children(node)
            node = inner[0] if len(inner) == 1 else None
        if node is not None and node.type == "method_invocation":
            owner = self.library_receiver(node, caller, variables)
            name = caller.owner.unit.text(node.child_by_field_name("name"))
            return _LIBRARY_RETURNS.get((owner, name)) if owner else None
        if node is not None and node.type == "object_creation_expression":
            if any(child.type == "class_body" for child in node.named_children):
                return None
            return self.declared_type(node.child_by_field_name("type"), caller.owner, erase=True)
        receiver, _ = self.receiver(call, caller, variables)
        if receiver is None and node is not None and node.type != "identifier":
            receiver = self.argument_type(node, caller.owner, variables)
        return receiver

    def type_name(self, raw: str, owner: JavaClass) -> str | None:
        raw = "".join(raw.split())
        if raw in _PRIMITIVES:
            return raw
        if not _NAME.fullmatch(raw) or raw == "var":
            return None
        if "." in raw:
            if raw.split(".", 1)[0] in owner.shadowed_types:
                return None
            return raw
        if raw in owner.shadowed_types:
            return None
        imported = owner.unit.imports.get(raw)
        if imported:
            return next(iter(imported)) if len(imported) == 1 else None
        same_package = f"{owner.unit.package}.{raw}" if owner.unit.package else raw
        if same_package in self.classes:
            return same_package
        return f"java.lang.{raw}" if not owner.unit.wildcard_imports and raw in _JAVA_LANG else None

    def declared_type(
        self, node: Node | None, owner: JavaClass, *, erase: bool = False
    ) -> str | None:
        if erase and node is not None and node.type == "generic_type":
            node = node.named_children[0]
        return (
            self.type_name(owner.unit.text(node), owner)
            if node and node.type in _TYPE_NODES
            else None
        )

    def created_member(self, node: Node | None, caller: JavaMethod) -> JavaClass | None:
        """The member class of `new Name()`, whose exact runtime type is known at the call."""
        if node is None or node.type != "object_creation_expression":
            return None
        parts = children(node)
        kind = node.child_by_field_name("type")
        arguments = node.child_by_field_name("arguments")
        if kind is None or kind.type != "type_identifier" or parts != (kind, arguments):
            return None  # Excludes an outer instance, type arguments and an anonymous body.
        if children(arguments):
            return None
        name = caller.owner.unit.text(kind)
        if any(
            item.type in {"class_declaration", "record_declaration", "type_parameter"}
            and name in caller.owner.unit.text(item).split("{", 1)[0].split()
            for item in nodes(caller.node)
        ):
            return None
        return caller.owner.members.get(name)

    def variables(
        self, caller: JavaMethod, call: Node, *, erase: bool = False
    ) -> dict[str, str | None]:
        """Infer only simple declarations visible at the call site."""
        unit = caller.owner.unit
        types: dict[str, list[str | None]] = defaultdict(list)
        for param in caller.parameters:
            name = param.child_by_field_name("name")
            if name:
                declared = (
                    param.child_by_field_name("type")
                    if not param.child_by_field_name("dimensions")
                    else None
                )
                types[unit.text(name)].append(
                    self.declared_type(declared, caller.owner, erase=erase)
                )
        for field in self.field_names(caller):
            types[field].append(None)
        if caller.body is not None:
            for node in nodes(caller.body, skip=_LOCAL_SCOPES):
                if node.type in _UNSUPPORTED_LOCALS:
                    # These declarations can shadow a known type or variable.
                    for child in nodes(node):
                        if child.type == "identifier":
                            types[unit.text(child)].append(None)
                if node.type == "enhanced_for_statement":
                    # Only the loop variable is declared here. The body is read like other code.
                    name = node.child_by_field_name("name")
                    loop = node.child_by_field_name("body")
                    simple = not node.child_by_field_name("dimensions")
                    inside = loop is not None and _contains(loop, call)
                    kind = node.child_by_field_name("type") if inside and simple else None
                    types[unit.text(name)].append(
                        self.declared_type(kind, caller.owner, erase=erase)
                    )
                if node.type != "variable_declarator":
                    continue
                declaration = node.parent
                name = node.child_by_field_name("name")
                if declaration is None or name is None:
                    continue
                scope = declaration.parent
                visible = (
                    scope is not None and _contains(scope, call) and name.end_byte < call.start_byte
                )
                kind = (
                    declaration.child_by_field_name("type")
                    if visible and not node.child_by_field_name("dimensions")
                    else None
                )
                types[unit.text(name)].append(self.declared_type(kind, caller.owner, erase=erase))
        return {name: kinds[0] if len(kinds) == 1 else None for name, kinds in types.items()}

    @staticmethod
    def field_names(caller: JavaMethod) -> set[str]:
        """Fields visible in a method, including those of an enclosing class."""
        names: set[str] = set()
        owner: JavaClass | None = caller.owner
        while owner is not None:
            for field in children(owner.node.child_by_field_name("body")):
                if field.type == "field_declaration":
                    names.update(
                        owner.unit.text(child.child_by_field_name("name"))
                        for child in children(field)
                        if child.type == "variable_declarator"
                    )
            owner = owner.outer
        return names

    def argument_type(
        self, node: Node, owner: JavaClass, variables: dict[str, str | None]
    ) -> str | None:
        if node.type == "identifier":
            return variables.get(owner.unit.text(node))
        if node.type == "cast_expression":
            return self.declared_type(node.child_by_field_name("type"), owner)
        if node.type == "parenthesized_expression":
            inner = children(node)
            return self.argument_type(inner[0], owner, variables) if len(inner) == 1 else None
        if node.type.endswith("_integer_literal"):
            return "long" if owner.unit.text(node).lower().endswith("l") else "int"
        if node.type.endswith("_floating_point_literal"):
            return "float" if owner.unit.text(node).lower().endswith("f") else "double"
        return {
            "string_literal": "java.lang.String",
            "character_literal": "char",
            "true": "boolean",
            "false": "boolean",
        }.get(node.type)

    def signature(self, method: JavaMethod) -> tuple[str | None, ...] | None:
        if method.node.child_by_field_name("type_parameters") or any(
            p.type != "formal_parameter" or p.child_by_field_name("dimensions")
            for p in method.parameters
        ):
            return None
        return tuple(
            self.declared_type(p.child_by_field_name("type"), method.owner)
            for p in method.parameters
        )

    def receiver(
        self,
        call: Node,
        caller: JavaMethod,
        variables: dict[str, str | None],
    ) -> tuple[str | None, str]:
        receiver = call.child_by_field_name("object")
        if receiver is None:
            if caller.owner.unit.static_imports:
                return None, "implicit"
            return caller.owner.name, "implicit"
        if receiver.type == "this":
            return caller.owner.name, "instance"
        if receiver.type not in {"identifier", "field_access"}:
            return None, "unknown"
        name = "".join(caller.owner.unit.text(receiver).split())
        prefix = name.split(".", 1)[0]
        if prefix in variables:
            return (variables[prefix] if name == prefix else None), "instance"
        if any(
            item.type in {"class_declaration", "record_declaration"}
            and caller.owner.unit.text(item.child_by_field_name("name")) == prefix
            for item in nodes(caller.node)
        ):
            return None, "unknown"
        return self.type_name(name, caller.owner), "static"

    def match(
        self,
        site: CallSite,
        call: Node,
        caller: JavaMethod,
    ) -> tuple[JavaMethod, tuple[str, ...]] | tuple[Mismatch, str]:
        """The method and its parameter types, or a status and the reason for it."""
        variables = self.variables(caller, call)
        object_node = call.child_by_field_name("object")
        created = self.created_member(object_node, caller)
        receiver, mode = (
            (created.name, "created") if created else self.receiver(call, caller, variables)
        )
        if object_node is not None and object_node.type == "this" and "static" in caller.modifiers:
            return "unsupported", "A static caller has no this receiver."
        owners = [created] if created else self.classes.get(receiver or "", [])
        if not owners:
            return "unresolved", "Receiver is unknown or outside the authorized Java source index."
        if len(owners) != 1:
            return "ambiguous", "The receiver has multiple class declarations."
        owner = owners[0]
        # A class with a reviewed superclass is a target only for its own unqualified calls.
        own = owner is caller.owner and mode == "implicit" and owner.examinable
        if not owner.supported and not own and not created:
            return "unsupported", "The receiver has unsupported class or inheritance semantics."

        arguments = children(call.child_by_field_name("arguments"))
        actual = tuple(self.argument_type(arg, caller.owner, variables) for arg in arguments)
        named = [method for method in owner.methods if method.name == site.method]
        potential = []
        for method in named:
            signature = self.signature(method)
            if signature is not None and len(signature) != len(actual):
                continue
            if signature is not None and any(
                left is not None and right is not None and left != right
                for left, right in zip(actual, signature, strict=True)
            ):
                continue
            potential.append((method, signature))
        # Implicit conversions might apply when no exact signature can be established.
        if not potential:
            return "unresolved", "No supported method matches the call's exact argument types."
        if len(potential) > 1:
            return "ambiguous", "Multiple method signatures still fit the available arguments."
        method, signature = potential[0]
        if signature is None or None in signature or None in actual:
            return "unresolved", "The call or declaration has an unsupported or unknown type."
        if owner.unit.package != caller.owner.unit.package and (
            "public" not in owner.modifiers or "public" not in method.modifiers
        ):
            return "unsupported", "The target is outside the supported visibility rules."
        if "private" in method.modifiers and caller.owner is not owner:
            return "unsupported", "The target is private to another class."
        static = "static" in method.modifiers
        if own and not owner.supported and not {"private", "static"} <= method.modifiers:
            return "unsupported", "Only private static targets are supported in this class."
        if (
            mode == "static"
            and not static
            or mode == "implicit"
            and "static" in caller.modifiers
            and not static
        ):
            return "unsupported", "The call does not have a supported static or instance receiver."
        if (
            not static
            and not created
            and "final" not in owner.modifiers
            and not method.modifiers & {"final", "private"}
        ):
            return "unsupported", "The target can be overridden at runtime."
        if method.body is None:
            return "unresolved", "The method has no source implementation."
        return method, tuple(arg for arg in signature if arg is not None)

    def walk(
        self,
        unit: Unit,
        call: Node,
        depth: int,
        visited: frozenset[tuple[str, int]],
    ) -> JavaResolution:
        site = _call_site(unit, call)
        if not self.remaining_calls or depth == 0:
            return JavaResolution(
                status="limit", reason="Call count or helper-depth limit reached.", call=site
            )
        self.remaining_calls -= 1
        caller = self.caller(unit, call)
        if caller is None:
            return JavaResolution(
                status="unsupported",
                reason="Caller scope is outside the supported subset.",
                call=site,
            )
        caller_name = f"{caller.owner.name}.{caller.name}"
        target, detail = self.match(site, call, caller)
        if isinstance(target, str):
            assert isinstance(detail, str)
            return JavaResolution(
                status=target,
                reason=detail,
                call=site,
                caller=caller_name,
                library=target == "unresolved" and self.is_library_call(call, caller),
            )
        assert not isinstance(detail, str)
        active = visited | {caller.key}
        if target.key in active:
            return JavaResolution(
                status="recursive",
                reason="The call returns to an active method in this chain.",
                call=site,
                caller=caller_name,
            )
        try:
            implementation = self.evidence.read_reference(target.owner.unit.reference(target.node))
        except EvidenceLimitError:
            return JavaResolution(
                status="limit",
                reason="The target implementation exceeds the evidence span budget.",
                call=site,
                caller=caller_name,
            )
        descendants = []
        for child in method_calls(target):
            resolved = self.walk(target.owner.unit, child, depth - 1, active)
            descendants.append(resolved)
            if resolved.status == "limit":
                break
        return JavaResolution(
            status="resolved",
            reason="One supported declaration matches the call.",
            complete=all(item.complete for item in descendants),
            caller=caller_name,
            call=site,
            target=MethodTarget(
                owner=target.owner.name,
                method=target.name,
                parameter_types=detail,
                implementation=implementation,
            ),
            calls=tuple(descendants),
        )


def resolve_call(
    evidence: RepositoryEvidence,
    path: str,
    line: int,
    *,
    column: int | None = None,
    max_depth: int = 2,
) -> JavaResolution:
    """Resolve a call at a one-based line and optional UTF-8 byte column of its method name."""
    if not 1 <= max_depth <= 4 or line < 1 or (column is not None and column < 1):
        raise ValueError("Expected a positive source location and a helper depth of 1 to 4.")
    original = evidence.read_span(java_path(path), line, line)
    lookup = Lookup(evidence)
    unit = lookup.units.get(original.reference.path)
    if unit is None or unit.digest != original.reference.file_sha256:
        raise EvidenceError("Caller source changed while building the Java index.")
    if any(item.unsupported for item in lookup.units.values()):
        return JavaResolution(
            status="unsupported",
            reason="The source index contains a parse error or Java Unicode escape.",
        )
    choices = []
    for node in nodes(unit.tree):
        if node.type == "method_invocation":
            site = _call_site(unit, node)
            if site.line == line and (column is None or site.column == column):
                choices.append((node, site))
                if len(choices) > _MAX_CALLS:
                    return JavaResolution(status="limit", reason="Too many calls at this location.")
    if not choices:
        return JavaResolution(
            status="unresolved", reason="No Java method call starts at the supplied location."
        )
    if len(choices) > 1:
        return evidence._bound_output(
            JavaResolution(
                status="ambiguous",
                reason="Multiple calls start on this line. Specify a method-name column.",
                alternatives=tuple(site for _, site in choices),
            )
        )
    result = lookup.walk(unit, choices[0][0], max_depth, frozenset())
    evidence.read_reference(original.reference)
    try:
        return evidence._bound_output(result)
    except EvidenceLimitError:
        return JavaResolution(
            status="limit", reason="The result exceeds the combined evidence output budget."
        )


def _variables_near(lookup: Lookup, method: JavaMethod, start: int, end: int):
    """Return a test for whether a call may share data with the reported lines.

    Variables are linked when one simple statement mentions both. The relation ignores order and
    direction, so it includes more calls than a precise data-flow analysis would.
    """
    unit = method.owner.unit
    known = set(lookup.variables(method, method.node))

    def names(node: Node) -> set[str]:
        return {unit.text(item) for item in nodes(node) if item.type == "identifier"} & known

    assert method.body is not None
    linked = {
        unit.text(item)
        for item in nodes(method.body)
        if item.type == "identifier" and start <= unit.location(item.start_byte)[0] <= end
    } & known
    groups = [names(item) for item in nodes(method.body) if item.type in _SIMPLE_STATEMENTS]
    while True:
        grown = linked.union(*(group for group in groups if group & linked))
        if grown == linked:
            break
        linked = grown

    def relevant(call: Node) -> bool:
        receiver = call.child_by_field_name("object")
        if receiver is None or receiver.type == "this":
            return True  # Another method of this class can change its fields.
        statement = call.parent
        while statement is not None and statement.type not in _SIMPLE_STATEMENTS:
            if statement.type.endswith("_statement") or statement.type in _LOCAL_SCOPES:
                return True  # Conditions, returns and lambdas are kept without further analysis.
            statement = statement.parent
        return statement is None or bool(names(statement) & linked)

    return relevant


def find_candidates(
    evidence: RepositoryEvidence,
    reference: SourceReference,
    covered: tuple[tuple[int, int], ...],
    *,
    alert: tuple[tuple[int, int], tuple[int, int]] | None = None,
) -> CandidateSearch:
    """Classify calls on the captured line ranges of one evidenced file.

    An alert range adds relevance and reports relevant calls in its method that lie outside the
    captured lines. A gap means the list may be incomplete and cannot rule out a missing helper.
    """
    try:
        lookup = Lookup(evidence)
    except EvidenceIntegrityError:
        raise
    except EvidenceError:
        return CandidateSearch(gap="source_index_unavailable")
    unit = lookup.units.get(reference.path)
    if unit is None or unit.digest != reference.file_sha256:
        raise EvidenceIntegrityError("Source changed while listing candidate calls.")
    if any(item.unsupported for item in lookup.units.values()):
        return CandidateSearch(gap="unsupported_source_index")

    alert_method = near = None
    if alert:
        alert_method = next(
            (
                method
                for method in lookup.methods.values()
                if method.owner.unit is unit
                and method.body is not None
                and unit.location(method.node.start_byte)[0] <= alert[0][0]
                and alert[1][0] <= unit.location(method.node.end_byte - 1)[0]
            ),
            None,
        )
        if alert_method:
            near = _variables_near(lookup, alert_method, alert[0][0], alert[1][0])

    found: list[CallCandidate] = []
    unread: set[int] = set()
    gap = None
    examined = 0
    kind: CandidateKind
    for node in nodes(unit.tree):
        if node.type != "method_invocation":
            continue
        site = _call_site(unit, node)
        inside = any(start <= site.line <= end for start, end in covered)
        in_alert_method = alert_method is not None and _contains(alert_method.node, node)
        if not inside and not (in_alert_method and alert and site.line <= alert[1][0]):
            continue
        examined += 1
        if examined > _MAX_EXAMINED_CALLS:
            gap = "candidate_limit"
            break
        caller = lookup.caller(unit, node)
        if caller is None:
            kind, reason = "unsupported", "Caller scope is outside the supported subset."
        else:
            target, detail = lookup.match(site, node, caller)
            if not isinstance(target, str):
                kind, reason = "project", "One supported declaration matches the call."
            else:
                assert isinstance(detail, str)
                reason = detail
                if target != "unresolved":
                    kind = target
                elif lookup.is_library_call(node, caller):
                    kind = "library"
                else:
                    kind = "unavailable"
        on_alert = alert is not None and alert[0][0] <= site.line <= alert[1][0]
        relevant = (
            on_alert or near is None or not in_alert_method or alert_method is None or near(node)
        )
        # The reported call is the subject of the review. Its own missing body is expected.
        if (
            kind == "unavailable"
            and alert
            and (unit.location(node.start_byte), unit.location(node.end_byte)) == alert
        ):
            relevant = False
        if not inside:
            if relevant and kind != "library":
                unread.add(site.line)
            continue
        receiver = node.child_by_field_name("object")
        owner = "".join(unit.text(receiver).split())
        prefix = "" if receiver is None else f"{owner if _NAME.fullmatch(owner) else '(...)'}."
        found.append(
            CallCandidate(
                call=site,
                label=anonymize_source(f"{prefix}{site.method}")[:120],
                kind=kind,
                reason=reason,
                relevant=relevant,
            )
        )
    if len(found) > _MAX_CALLS:
        gap = "candidate_limit"
        line = alert[0][0] if alert else reference.start_line
        found.sort(key=lambda item: (not item.relevant, abs(item.call.line - line)))
    kept = sorted(found[:_MAX_CALLS], key=lambda item: (item.call.line, item.call.column))
    if len(unread) > _MAX_CALLS:
        gap = "candidate_limit"
    return CandidateSearch(
        candidates=tuple(kept), unread_lines=tuple(sorted(unread)[-_MAX_CALLS:]), gap=gap
    )
