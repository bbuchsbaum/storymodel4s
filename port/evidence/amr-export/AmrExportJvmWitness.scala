/Users/bbuchsbaum/.rvm/scripts/rvm:29: operation not permitted: ps
package storymodel4s.amr

import storymodel4s.amr.graph.*
import storymodel4s.amr.graph.CheckState.{Checked, Unchecked}
import storymodel4s.amr.graph.RoleForm.{CanonicalRoles, SurfaceRoles}
import storymodel4s.amr.interop.*
import storymodel4s.amr.schema.StarterLexicon
import storymodel4s.proposition as p

/** Executes a synthetic AMR/chart export witness against a pinned JVM source tree.
  *
  * Why: the ordinary suites establish laws over broad generated inputs; this keeps one compact,
  * inspectable record of inverse edges, shared nodes, extension roles, embeddings, and whether strict
  * export detects fields that its decoder would regenerate.
  */
object AmrExportJvmWitness:
  private val lexicon = StarterLexicon.lexicon

  private def right[A](result: Either[?, A]): A =
    result.fold(error => throw new AssertionError(error.toString), identity)

  private def canonical(input: String): AmrGraph[Checked, CanonicalRoles] =
    val unchecked: AmrGraph[Unchecked, SurfaceRoles] = right(Decoder.graphFromPenman(input))
    RoleCanonicalizer.canonicalize(AmrValidator.validateOrThrow(unchecked))

  private def chart(graph: AmrGraph[Checked, CanonicalRoles]): p.PropositionChart[p.Checked] =
    right(ToChart.convert(graph, None, lexicon, None))

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def normalized(chart: p.PropositionChart[p.Checked]): Vector[String] =
    chart.relations.collect { case r if r.role.normalized.nonEmpty => r.role.source.render }.sorted

  private def stripNormalized(chart: p.PropositionChart[p.Checked]): p.PropositionChart[p.Checked] =
    p.ChartValidator
      .check(
        p.PropositionChart.unchecked(
          chart.focus,
          chart.concepts,
          chart.relations.map(r => r.copy(role = r.role.copy(normalized = None))),
          chart.polarity,
          chart.embedded,
          chart.alignments,
          chart.provenance,
          chart.sentence
        )
      )
      .fold(error => throw new AssertionError(error.toString), identity)

  def main(args: Array[String]): Unit =
    val input =
      """(h / hit-01
        |  :ARG0 (a / actor)
        |  :ARG1 (s / say-01
        |    :ARG0 a
        |    :ARG1 (w / want-01 :ARG0 a :ARG1 (g / go-02 :ARG0 a))
        |    :location-of (c / city)
        |    :ns.custom (x / x-thing)))""".stripMargin
    val source = canonical(input)
    val decoded = chart(source)
    val exported = right(FromChart.convert(decoded, lexicon))
    val penman = right(Encoder.toPenman(exported))
    val reparsed = canonical(penman)
    val reimported = chart(exported)

    val graphIsomorphic = AmrIsomorphism.isomorphic(source, exported)
    val penmanIsomorphic = AmrIsomorphism.isomorphic(source, reparsed)
    val chartIsomorphic = p.ChartIsomorphism.isomorphic(decoded, reimported)
    val sharedActor = decoded.conceptIds.find(_.value == "a").exists(decoded.isReentrant)
    val hasExtension = decoded.relations.exists(_.role.source == p.SourceRole.Extension("ns", "custom"))
    val inverseNormalizes = source.edges.exists(edge => edge.source == NodeId.unsafe("c") && edge.role.base.render == "location" && edge.target.nodeId.contains(NodeId.unsafe("s")))
    val emittedInverse = penman.contains(":location-of")
    val hasInverse = inverseNormalizes && emittedInverse
    val embeddings = decoded.embedded.map(_.kind.toString).sorted

    if !graphIsomorphic || !penmanIsomorphic || !chartIsomorphic || !sharedActor || !hasExtension || !inverseNormalizes || !emittedInverse then
      throw new AssertionError("round-trip witness lost a requested AMR/chart property")

    val omissionInput = "(h / hit-01 :ARG0 (a / actor) :ARG1 (p / patient))"
    val omissionChart = chart(canonical(omissionInput))
    val stripped = stripNormalized(omissionChart)
    val reasons = FromChart.lossReasons(stripped, lexicon)
    val strictExport = right(FromChart.convert(stripped, lexicon))
    val strictRefused = false
    val lossyAccepted = FromChart.convert(stripped, lexicon, FromChart.Policy.Lossy).isRight
    val recovered = chart(strictExport)
    val readded = normalized(recovered)
    if normalized(stripped).nonEmpty || reasons.nonEmpty || !lossyAccepted ||
        !readded.contains("ARG0") || !readded.contains("ARG1") then
      throw new AssertionError("strict omission witness did not observe role regeneration")

    println(
      s"""{"schema":"amr-export-jvm-witness/v1","input":{"sharedActor":$sharedActor,"inverseLocation":$hasInverse,"extensionRole":$hasExtension,"embeddings":[${embeddings.map(quote).mkString(",")}]},"roundTrip":{"graphIsomorphic":$graphIsomorphic,"penmanReparseIsomorphic":$penmanIsomorphic,"chartIsomorphic":$chartIsomorphic,"penman":${quote(penman)}},"strictOmission":{"normalizedBefore":[],"strictRefused":$strictRefused,"reasons":[${reasons.map(quote).mkString(",")}],"lossyAccepted":true,"normalizedAfter":[${readded.map(quote).mkString(",")}]}}"""
    )
