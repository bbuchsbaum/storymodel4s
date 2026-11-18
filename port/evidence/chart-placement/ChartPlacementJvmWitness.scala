package storymodel4s.document

import storymodel4s.core.*
import storymodel4s.proposition.*

/** Emits synthetic JVM measurements of quotation containment and held-chart traversal.
  *
  * Copy this file into `document/src/test/scala/storymodel4s/document/` of a standalone clone at
  * the recorded revision. All text is abstract punctuation/tokens; this invokes production
  * [[QuotationScan]] and [[ContextPlacement.heldChain]], not a reimplementation.
  */
object ChartPlacementJvmWitness:
  private val Revision = "373142421b49ab2e74555828816e1ff7d23807da"

  private def id(value: String): ConceptId = ConceptId.unsafe(value)

  private def chart(embeddings: Vector[EmbeddedProposition]): PropositionChart[Unchecked] =
    val concepts = embeddings.flatMap(e => Vector(e.container, e.content)).distinct.map { concept =>
      concept -> Concept.predicate(concept.toString)
    }.toMap
    PropositionChart.unchecked(None, concepts, Vector.empty, embedded = embeddings)

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def spanJson(span: TextSpan): String =
    s"{\"start\":${span.start},\"endExclusive\":${span.endExclusive}}"

  private def containmentJson(value: QuotationContainment): String = value match
    case QuotationContainment.Outside => "{\"kind\":\"Outside\"}"
    case QuotationContainment.Inside(chain) =>
      s"{\"kind\":\"Inside\",\"enclosing\":${chain.toVector.map(spanJson).mkString("[", ",", "]")}}"
    case QuotationContainment.Straddling(quotation) =>
      s"{\"kind\":\"Straddling\",\"quotation\":${spanJson(quotation)}}"

  private def chainJson(result: Either[PlacementRefusal, Vector[EmbeddedProposition]]): String = result match
    case Right(steps) =>
      val encoded = steps.map { step =>
        s"{\"container\":${quote(step.container.toString)},\"kind\":${quote(step.kind.toString)},\"content\":${quote(step.content.toString)}}"
      }.mkString("[", ",", "]")
      s"{\"result\":\"Right\",\"steps\":$encoded}"
    case Left(refusal) => s"{\"result\":\"Left\",\"refusal\":${quote(refusal.render)}}"

  private def boundaryIsSplit(text: String, offset: Int): Boolean =
    offset > 0 && offset < text.length &&
    Character.isHighSurrogate(text.charAt(offset - 1)) && Character.isLowSurrogate(text.charAt(offset))

  private def quotationJson: String =
    val text = "“A “B” C”"
    val scan = QuotationScan.of(text).fold(d => throw new IllegalStateException(d.render), identity)
    val crossing = TextSpan.unsafe(1, 5)
    val ordinary = TextSpan.unsafe(4, 5)
    val emojiText = "😀“A”"
    val emojiScan = QuotationScan.of(emojiText).fold(d => throw new IllegalStateException(d.render), identity)
    // TextSpan is only an interval. This deliberately split surrogate pair is accepted here and
    // demonstrates why source/chart validators must enforce UTF-16 boundaries separately.
    val split = TextSpan.unsafe(1, 3)
    val units = split.slice(emojiText).fold(e => throw new IllegalStateException(e.message), identity).map(_.toInt)
    s"{\"nested\":{\"text\":${quote(text)},\"spans\":${scan.spans.map(spanJson).mkString("[", ",", "]")},\"innerBoundaryCrossing\":{\"span\":${spanJson(crossing)},\"containment\":${containmentJson(scan.containment(crossing))}},\"ordinaryNested\":{\"span\":${spanJson(ordinary)},\"containment\":${containmentJson(scan.containment(ordinary))}}},\"utf16Split\":{\"text\":${quote(emojiText)},\"textLength\":${emojiText.length},\"quotationSpans\":${emojiScan.spans.map(spanJson).mkString("[", ",", "]")},\"span\":${spanJson(split)},\"startCutsSurrogatePair\":${boundaryIsSplit(emojiText, split.start)},\"sliceCodeUnits\":${units.mkString("[", ",", "]")},\"containment\":${containmentJson(emojiScan.containment(split))}}}"

  private def chainsJson: String =
    val ordered = chart(
      Vector(
        EmbeddedProposition(id("say"), EmbeddingKind.Speech, id("think")),
        EmbeddedProposition(id("think"), EmbeddingKind.Belief, id("content"))
      )
    )
    val ambiguous = chart(
      Vector(
        EmbeddedProposition(id("say"), EmbeddingKind.Speech, id("content")),
        EmbeddedProposition(id("think"), EmbeddingKind.Belief, id("content"))
      )
    )
    val cyclic = chart(
      Vector(
        EmbeddedProposition(id("left"), EmbeddingKind.Speech, id("right")),
        EmbeddedProposition(id("right"), EmbeddingKind.Belief, id("left"))
      )
    )
    s"{\"ordered\":${chainJson(ContextPlacement.heldChain(ordered, id("content")))},\"ambiguous\":${chainJson(ContextPlacement.heldChain(ambiguous, id("content")))},\"cyclic\":${chainJson(ContextPlacement.heldChain(cyclic, id("right")))} }"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":\"storymodel4s/chart-placement-jvm-witness/v1\",\"referenceSha\":${quote(Revision)},\"quotation\":$quotationJson,\"heldChain\":$chainsJson}"
    )
