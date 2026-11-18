package storymodel4s.amr

import storymodel4s.amr.graph.*
import storymodel4s.amr.graph.CheckState.{Checked, Unchecked}
import storymodel4s.amr.graph.RoleForm.{CanonicalRoles, SurfaceRoles}
import storymodel4s.amr.interop.ToChart
import storymodel4s.amr.schema.*
import storymodel4s.proposition as p

/** Emits deterministic Scala/JVM evidence for the starter frame lexicon and its consumers.
  *
  * The graphs and custom tags below are synthetic identifiers. The runner deliberately invokes
  * production `ToChart` and `SchemaChecker`; it is not a second implementation of either.
  */
object FrameLexiconJvmEvidence:

  private def quote(value: String): String =
    val escaped = value.flatMap {
      case '\\' => "\\\\"
      case '"'  => "\\\""
      case '\b' => "\\b"
      case '\f' => "\\f"
      case '\n' => "\\n"
      case '\r' => "\\r"
      case '\t' => "\\t"
      case c if c < ' ' => f"\\u${c.toInt}%04x"
      case c => c.toString
    }
    s"\"$escaped\""

  private def canonical(s: String): AmrGraph[Checked, CanonicalRoles] =
    val unchecked: AmrGraph[Unchecked, SurfaceRoles] =
      Decoder.graphFromPenman(s).fold(error => throw new AssertionError(error), identity)
    RoleCanonicalizer.canonicalize(AmrValidator.validateOrThrow(unchecked))

  private def starterJson: String =
    val frames = StarterLexicon.lexicon.frames.toVector.sortBy(_.id.value).map { frame =>
      val aliases = frame.aliases.toVector.map(_.value).sorted.map(quote).mkString("[", ",", "]")
      val arguments = frame.arguments.values.toVector.sortBy(_.index.value).map { argument =>
        val tag = argument.functionalTag.map(tag => quote(tag.render)).getOrElse("null")
        val required = argument.cardinality == Cardinality.Required
        s"{\"index\":${argument.index.value},\"description\":${quote(argument.description)},\"functional_tag\":$tag,\"required\":$required}"
      }.mkString("[", ",", "]")
      s"{\"id\":${quote(frame.id.value)},\"gloss\":${quote(frame.gloss)},\"aliases\":$aliases,\"arguments\":$arguments}"
    }.mkString("[", ",", "]")
    s"{\"version\":${quote(StarterLexicon.version)},\"frames\":$frames}"

  private def normalized(role: Option[p.ParticipantRole]): String = role match
    case None => "null"
    case Some(p.ParticipantRole.Custom(namespace, label)) =>
      s"{\"kind\":\"Custom\",\"namespace\":${quote(namespace)},\"label\":${quote(label)}}"
    case Some(value) => s"{\"kind\":${quote(value.toString)}}"

  private def observedRole(
      name: String,
      graph: String,
      lexicon: FrameLexicon
  ): String =
    val chart = ToChart.convert(canonical(graph), None, lexicon, None)
      .fold(error => throw new AssertionError(error.message), identity)
    val role = chart.relations.find(_.role.source.render == "ARG0").flatMap(_.role.normalizedRole)
    s"{\"name\":${quote(name)},\"normalized\":${normalized(role)}}"

  private def findingName(finding: SchemaFinding): String = finding match
    case SchemaFinding.UnknownFrame(_, _) => "UnknownFrame"
    case SchemaFinding.UnlicensedArgument(_, _, _) => "UnlicensedArgument"
    case SchemaFinding.MissingRequiredArgument(_, _, _) => "MissingRequiredArgument"
    case SchemaFinding.DuplicateArgument(_, _, _) => "DuplicateArgument"

  private def schemaFindings(graph: String, lexicon: FrameLexicon): String =
    SchemaChecker.check(canonical(graph), lexicon).map { finding =>
      s"{\"finding\":${quote(findingName(finding))},\"severity\":${quote(finding.severity.toString)}}"
    }.mkString("[", ",", "]")

  def main(args: Array[String]): Unit =
    val evidenceLexicon = InMemoryLexicon.of(
      "frame-lexicon-evidence-1",
      Frames.frame("tagged-01", "synthetic known tag", Frames.arg(0, "role", " pag ")),
      Frames.frame(
        "padded-01",
        "synthetic non-breaking-space tag",
        Frames.arg(0, "role", "\u00a0PAG\u00a0")
      ),
      Frames.frame("custom-01", "synthetic custom tag", Frames.arg(0, "role", " x-new ")),
      Frames.frame("untagged-01", "synthetic untagged", Frames.arg(0, "role")),
      Frames.frame("required-01", "synthetic required", Frames.arg(0, "role", required = true))
    )
    val normalization = Vector(
      observedRole("known-tag", "(k / tagged-01 :ARG0 (x / entity))", evidenceLexicon),
      observedRole("nbsp-tag", "(p / padded-01 :ARG0 (x / entity))", evidenceLexicon),
      observedRole("custom-tag", "(c / custom-01 :ARG0 (x / entity))", evidenceLexicon),
      observedRole("untagged", "(u / untagged-01 :ARG0 (x / entity))", evidenceLexicon),
      observedRole("unknown-frame", "(z / absent-01 :ARG0 (x / entity))", evidenceLexicon),
      observedRole("abstract-91", "(h / have-org-role-91 :ARG0 (x / entity))", StarterLexicon.lexicon)
    ).mkString("[", ",", "]")
    val checker = Vector(
      s"{\"name\":\"duplicate\",\"findings\":${schemaFindings("(d / tagged-01 :ARG0 (x / entity) :ARG0 (y / entity))", evidenceLexicon)}}",
      s"{\"name\":\"unlicensed\",\"findings\":${schemaFindings("(u / tagged-01 :ARG7 (x / entity))", evidenceLexicon)}}",
      s"{\"name\":\"missing-required\",\"findings\":${schemaFindings("(r / required-01)", evidenceLexicon)}}",
      s"{\"name\":\"unknown-frame\",\"findings\":${schemaFindings("(z / absent-01 :ARG0 (x / entity))", evidenceLexicon)}}"
    ).mkString("[", ",", "]")
    println(
      s"{\"schema\":\"frame-lexicon-jvm-evidence/v1\",\"starter_lexicon\":$starterJson,\"normalization\":$normalization,\"schema_checker\":$checker}"
    )
