package storymodel4s.probes

import cats.data.ValidatedNec
import munit.FunSuite
import scala.compiletime.testing.{typeCheckErrors, Error}
import storymodel4s.core.*
import storymodel4s.recall.*

/** The boundary and the factory laws of the recall detail atom and its inventory, from outside
  * `storymodel4s.recall`, where only the public factories are in reach.
  *
  * Text: the number-word string of `RecallInventorySuite`, reused unchanged. No story, film or
  * participant text.
  */
class RecallDetailUnforgeableSuite extends FunSuite:
  // Class dependencies force recompilation when a construction door changes shape. They cannot
  // name a member whose inaccessibility a probe asserts, so a mutation run still needs a clean.
  private val dependencies = Vector(classOf[RecallDetailAtom], classOf[DetailInventory])

  private val text = "one gap two three four five six seven eight"
  private val words =
    "\\S+".r.findAllMatchIn(text).map(m => TextSpan.unsafe(m.start, m.end)).toVector
  private def span(start: Int, end: Int): TextSpan = TextSpan.unsafe(start, end)
  private def set(spans: TextSpan*): SpanSet = SpanSet.unsafe(spans.map(SpanRef(_))*)

  /** A checked recall inventory over `text` whose unit `u<i>` has the extent `extents(i)`. */
  private def recall(
      extents: Vector[SpanSet],
      artifact: String,
      wordSpans: Vector[TextSpan] = words
  ): RecallInventory =
    val source = StorySource.fromText(text).toOption.get
    val units = extents.zipWithIndex.map { case (extent, i) =>
      val hull = extent.minSpan
      RecallUnit(
        RecallUnitId.unsafe(s"u$i"),
        i,
        extent,
        text.substring(hull.start, hull.endExclusive),
        DiscourseFunction.NotAssessed,
        ExpressedUncertainty.Unmarked,
        PropositionSketch.empty,
        None
      )
    }
    val graph = RecallGraph
      .validated(source, SurfaceAnalyzer.analyze(source), units, RecallRelations.empty)
      .toOption
      .get
    RecallInventory
      .of(graph, wordSpans, WordIdPolicy.inputArtifact(Checksum.ofText(artifact)))
      .toOption
      .get

  private val u0 = RecallUnitId.unsafe("u0")
  private val u1 = RecallUnitId.unsafe("u1")
  private val u2 = RecallUnitId.unsafe("u2")
  private val u9 = RecallUnitId.unsafe("u9")

  // u0 is "one" and "two" without the "gap" between them; u1 is "three four five"; u2 is the rest.
  private val pieces = Vector(set(span(0, 3), span(8, 11)), set(span(12, 27)), set(span(28, 43)))
  private val inventory = recall(pieces, "exact parsed artifact")
  // The same unitization read with another word artifact: same segmentation, another inventory.
  private val reparsed = recall(pieces, "another artifact")
  // Another unitization of the same text, which also has a unit called u0.
  private val resegmented =
    recall(Vector(set(span(0, 11)), set(span(12, 43))), "exact parsed artifact")
  // Recall order against text order: u0 is said first and stands later in the text than u1.
  private val reordered =
    recall(Vector(set(span(28, 43)), set(span(12, 27))), "exact parsed artifact")
  // Two units that share text: u0 is "three" and u1 is "three four five". A recall inventory
  // admits this when no word lies in both units, so the shared word is left out of the word list.
  private val sharing = recall(
    Vector(set(span(12, 17)), set(span(12, 27))),
    "exact parsed artifact",
    words.filterNot(_.overlaps(span(12, 17)))
  )

  private val three = set(span(12, 17))
  private val four = set(span(18, 22))
  private val five = set(span(23, 27))
  private val six = set(span(28, 31))
  private val seven = set(span(32, 37))
  private val eight = set(span(38, 43))

  private val episode =
    MemoryAddress.Episode(EpisodeId.unsafe("episode:target"), EpisodeScope.TargetSpecific)
  private val contentAddresses = Vector(
    episode,
    MemoryAddress.Episode(EpisodeId.unsafe("episode:other"), EpisodeScope.OtherSpecific),
    MemoryAddress.PersonalKnowledge(PersonalKnowledgeKind.AutobiographicalFact),
    MemoryAddress.GeneralKnowledge,
    MemoryAddress.Unresolved
  )
  private val contentKinds =
    DetailContentKind.values.toVector.filterNot(_ == DetailContentKind.Discourse)
  private val functions = Vector(
    InterviewDiscourseFunction.Metacognitive,
    InterviewDiscourseFunction.Editorial,
    InterviewDiscourseFunction.Evaluation,
    InterviewDiscourseFunction.ConversationalRepair,
    InterviewDiscourseFunction.TaskCommentary,
    InterviewDiscourseFunction.Association,
    InterviewDiscourseFunction.Inference
  )
  private val byId =
    DetailDiscourse.Function(InterviewDiscourseFunction.Repetition(DetailId.unsafe("detail:1")))

  private def content(
      unit: RecallUnitId,
      kind: DetailContentKind,
      support: SpanSet,
      address: MemoryAddress = episode,
      discourse: DetailDiscourse = DetailDiscourse.Content,
      in: RecallInventory = inventory
  ): ValidatedNec[DetailRefusal, RecallDetailAtom] =
    RecallDetailAtom.content(in, unit, kind, support, address, discourse)

  private def telling(
      unit: RecallUnitId,
      support: SpanSet,
      function: DetailDiscourse
  ): ValidatedNec[DetailRefusal, RecallDetailAtom] =
    RecallDetailAtom.discourse(inventory, unit, support, function)

  private def repeating(unit: RecallUnitId, support: SpanSet): DetailDiscourse =
    DetailDiscourse.Repetition(RepetitionTarget(unit, support))

  private def admitted[A](result: ValidatedNec[DetailRefusal, A]): A =
    result.fold(refused => fail(s"refused: ${refused.toChain.toList}"), identity)

  /** The refusals in order; an admitted value gives none, so an exact comparison fails on it. */
  private def refusals[A](result: ValidatedNec[DetailRefusal, A]): List[DetailRefusal] =
    result.fold(_.toChain.toList, _ => Nil)

  /** A probe must fail to compile, and for the stated reason rather than for a typing slip. */
  private def refused(errors: List[Error], because: String): Unit =
    assert(errors.nonEmpty, "the forge compiles")
    assert(errors.exists(_.message.contains(because)), errors.map(_.message).mkString("\n"))

  // ---- The boundary: compile-refusal probes, each with a control of the same form ----

  test("positive control: every probe form compiles against a plain case class") {
    assertEquals(dependencies.size, 2)
    assertEquals(
      typeCheckErrors("""import storymodel4s.core.*; new SpanRef(None, ??? : TextSpan)"""),
      Nil
    )
    assertEquals(
      typeCheckErrors("""import storymodel4s.core.*; SpanRef(None, ??? : TextSpan)"""),
      Nil
    )
    assertEquals(
      typeCheckErrors("""import storymodel4s.core.*; (r: SpanRef) => r.copy(unit = None)"""),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.core.*; SpanRef.fromProduct((None, ??? : TextSpan))"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.core.*; summon[scala.deriving.Mirror.ProductOf[SpanRef]]"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.core.*; (r: SpanRef) => r match { case SpanRef(_, s) => s }"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors("""import storymodel4s.core.*; (r: SpanRef) => (r: Product)"""),
      Nil
    )
    assertEquals(
      typeCheckErrors("""import storymodel4s.core.*; new OpaqueId("ProbeId") {}"""),
      Nil
    )
  }

  test("positive control: the checked factories and the readers compile") {
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (i: RecallInventory, u: RecallUnitId, s: SpanSet) => (RecallDetailAtom.content(i, u, DetailContentKind.Event, s, MemoryAddress.Unresolved, DetailDiscourse.Content), RecallDetailAtom.discourse(i, u, s, DetailDiscourse.Function(InterviewDiscourseFunction.Editorial)))"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => (a.id, a.segmentation, a.unit, a.kind, a.support, a.address, a.discourse, a.start, a.repeats)"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (i: RecallInventory, as: Vector[RecallDetailAtom]) => DetailInventory.of(i, Set.empty[RecallUnitId], as)"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory, a: RecallDetailAtom) => (i: RecallInventory) => (d.segmentation, d.describes(i), d.units, d.inventoried, d.details(a.unit), d.atoms, d.atom(a.id), d.size, d.repeatedBy(a))"""
      ),
      Nil
    )
  }

  test("a detail atom cannot be built with new") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new RecallDetailAtom(??? : DetailId, ??? : SegmentationId, ??? : RecallUnitId, DetailContentKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content)"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail atom has no apply") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallDetailAtom(??? : DetailId, ??? : SegmentationId, ??? : RecallUnitId, DetailContentKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content)"""
      ),
      "does not take parameters"
    )
  }

  test("a detail atom has no copy") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => a.copy(kind = DetailContentKind.Discourse)"""
      ),
      "copy is not a member"
    )
  }

  test("a detail atom has no fromProduct") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallDetailAtom.fromProduct((??? : DetailId, ??? : SegmentationId, ??? : RecallUnitId, DetailContentKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content))"""
      ),
      "fromProduct is not a member"
    )
  }

  test("a detail atom has no product mirror") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; summon[scala.deriving.Mirror.ProductOf[RecallDetailAtom]]"""
      ),
      "No given instance"
    )
  }

  test("a detail atom cannot be taken apart by a pattern") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => a match { case RecallDetailAtom(id, _, _, _, _, _, _) => id }"""
      ),
      "extractor"
    )
  }

  test("a detail atom is not a Product") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => (a: Product)"""
      ),
      "Required: Product"
    )
  }

  test("a detail atom cannot be subclassed") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new RecallDetailAtom(??? : DetailId, ??? : SegmentationId, ??? : RecallUnitId, DetailContentKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content) {}"""
      ),
      "final"
    )
  }

  test("a detail inventory cannot be built with new") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new DetailInventory(??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]])"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail inventory has no apply") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; DetailInventory(??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]])"""
      ),
      "does not take parameters"
    )
  }

  test("a detail inventory has no copy") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d.copy(units = Vector.empty)"""
      ),
      "copy is not a member"
    )
  }

  test("a detail inventory has no fromProduct") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; DetailInventory.fromProduct((??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]]))"""
      ),
      "fromProduct is not a member"
    )
  }

  test("a detail inventory has no product mirror") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; summon[scala.deriving.Mirror.ProductOf[DetailInventory]]"""
      ),
      "No given instance"
    )
  }

  test("a detail inventory cannot be taken apart by a pattern") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d match { case DetailInventory(_, units, _) => units }"""
      ),
      "extractor"
    )
  }

  test("a detail inventory is not a Product") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => (d: Product)"""
      ),
      "Required: Product"
    )
  }

  test("a detail inventory does not show the map it holds") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d.held"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail inventory cannot be subclassed") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new DetailInventory(??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]]) {}"""
      ),
      "final"
    )
  }

  // ---- The atom factories ----

  test("a content atom records its unit, kind, support, address and discourse function") {
    val atom = admitted(
      content(
        u1,
        DetailContentKind.Spatial,
        three,
        MemoryAddress.GeneralKnowledge,
        DetailDiscourse.Function(InterviewDiscourseFunction.Inference)
      )
    )
    assertEquals(atom.unit, u1)
    assertEquals(atom.kind, DetailContentKind.Spatial)
    assertEquals(atom.support, three)
    assertEquals(atom.start, 12)
    assertEquals(atom.address, MemoryAddress.GeneralKnowledge)
    assertEquals(atom.discourse, DetailDiscourse.Function(InterviewDiscourseFunction.Inference))
    assertEquals(atom.repeats, None)
    assertEquals(atom.segmentation, inventory.segmentation)
  }

  test("two kinds on one span are both admitted and get different identifiers") {
    val event = admitted(content(u1, DetailContentKind.Event, three))
    val attribute = admitted(content(u1, DetailContentKind.Attribute, three))
    assertEquals(event.support, attribute.support)
    assertNotEquals(event.id, attribute.id)
    val both = admitted(DetailInventory.of(inventory, Set(u1), Vector(event, attribute)))
    assertEquals(both.atoms, Vector(event, attribute))
  }

  test("an identifier is derived from the segmentation, the unit, the kind and the support") {
    val atom = admitted(content(u1, DetailContentKind.Event, three))
    // Pinned so that JVM, Scala.js and Native are held to one derivation.
    assertEquals(
      atom.id.value,
      "detail:22fa9f11b53df2483ac731826e2761ce3a715e24f3f089293989f3b893b5a5d8"
    )
    // Not from the address, the discourse function or the word parsing.
    val elsewhere = admitted(
      content(
        u1,
        DetailContentKind.Event,
        three,
        MemoryAddress.Unresolved,
        DetailDiscourse.Function(InterviewDiscourseFunction.Editorial)
      )
    )
    assertEquals(elsewhere.id, atom.id)
    assertEquals(admitted(content(u1, DetailContentKind.Event, three, in = reparsed)).id, atom.id)
    // From each of the four parts.
    assertNotEquals(admitted(content(u1, DetailContentKind.Event, four)).id, atom.id)
    assertNotEquals(admitted(content(u1, DetailContentKind.Temporal, three)).id, atom.id)
    val one = set(span(0, 3))
    assertNotEquals(
      admitted(content(u0, DetailContentKind.Event, one, in = resegmented)).id,
      admitted(content(u0, DetailContentKind.Event, one)).id
    )
    assertNotEquals(
      admitted(content(u1, DetailContentKind.Event, three, in = resegmented)).id,
      atom.id
    )
  }

  test("a support is held as the code units it covers") {
    val whole = admitted(content(u1, DetailContentKind.Event, set(span(12, 22))))
    val abutting = admitted(content(u1, DetailContentKind.Event, set(span(12, 17), span(17, 22))))
    val overlapping =
      admitted(content(u1, DetailContentKind.Event, set(span(12, 20), span(15, 22))))
    val anchored = admitted(
      content(
        u1,
        DetailContentKind.Event,
        SpanSet.unsafe(SpanRef(Some(SurfaceUnitId.unsafe("s0")), span(12, 22)))
      )
    )
    Vector(abutting, overlapping, anchored).foreach { other =>
      assertEquals(other.support, set(span(12, 22)))
      assertEquals(other, whole)
      assertEquals(other.hashCode, whole.hashCode)
    }
    // Runs that neither touch nor overlap stay apart.
    val apart = admitted(content(u1, DetailContentKind.Event, set(span(12, 17), span(18, 22))))
    assertEquals(apart.support, set(span(12, 17), span(18, 22)))
    assertNotEquals(apart.id, whole.id)
  }

  test("a unit the recall inventory lacks is refused") {
    assertEquals(
      refusals(content(u9, DetailContentKind.Event, three)),
      List(DetailRefusal.UnknownUnit(u9))
    )
    assertEquals(
      refusals(telling(u9, three, DetailDiscourse.Function(functions.head))),
      List(DetailRefusal.UnknownUnit(u9))
    )
  }

  test("an empty support span is refused") {
    // Both empty spans lie inside u1, so only emptiness can refuse them.
    assertEquals(
      refusals(content(u1, DetailContentKind.Event, set(span(13, 13)))),
      List(DetailRefusal.EmptySupport(u1))
    )
    assertEquals(
      refusals(content(u1, DetailContentKind.Event, set(span(12, 17), span(20, 20)))),
      List(DetailRefusal.EmptySupport(u1))
    )
    assertEquals(
      refusals(telling(u1, set(span(13, 13)), DetailDiscourse.Function(functions.head))),
      List(DetailRefusal.EmptySupport(u1))
    )
  }

  test("a support outside its unit's own spans is refused") {
    def outside(unit: RecallUnitId, support: SpanSet, run: TextSpan): Unit =
      assertEquals(
        refusals(content(unit, DetailContentKind.Event, support)),
        List(DetailRefusal.SupportOutsideUnit(unit, run))
      )
    // Inside the hull of u0 and in none of its pieces: the word between them.
    outside(u0, set(span(4, 7)), span(4, 7))
    // The hull of u0 itself.
    outside(u0, set(span(0, 11)), span(0, 11))
    // Wholly inside another unit.
    outside(u0, three, span(12, 17))
    // One code unit past either end of u1.
    outside(u1, set(span(23, 28)), span(23, 28))
    outside(u1, set(span(11, 17)), span(11, 17))
    // One piece inside and one outside.
    outside(u1, set(span(12, 17), span(28, 31)), span(28, 31))
    // Past the end of the transcript.
    outside(u2, set(span(38, 44)), span(38, 44))
    assertEquals(
      refusals(telling(u0, set(span(4, 7)), DetailDiscourse.Function(functions.head))),
      List(DetailRefusal.SupportOutsideUnit(u0, span(4, 7)))
    )
    // Controls: a whole unit, both pieces of a discontiguous unit, and one last code unit.
    assertEquals(admitted(content(u1, DetailContentKind.Event, pieces(1))).support, pieces(1))
    assertEquals(admitted(content(u0, DetailContentKind.Event, pieces(0))).support, pieces(0))
    assertEquals(admitted(content(u1, DetailContentKind.Event, set(span(26, 27)))).start, 26)
  }

  test("a discourse address on a content atom is refused") {
    for
      kind <- contentKinds
      function <- functions
    do
      assertEquals(
        refusals(content(u1, kind, three, MemoryAddress.Discourse(function))),
        List(DetailRefusal.DiscourseAddressOnContent(kind, function)),
        clue((kind, function))
      )
  }

  test("kind, address and discourse function are free of one another on a content atom") {
    val discourses = DetailDiscourse.Content +: functions.map(DetailDiscourse.Function(_)) :+
      repeating(u0, set(span(0, 3)))
    assertEquals(contentKinds.size, 10)
    for
      kind <- contentKinds
      address <- contentAddresses
      discourse <- discourses
    do
      val atom = admitted(content(u1, kind, three, address, discourse))
      assertEquals((atom.kind, atom.address, atom.discourse), (kind, address, discourse))
  }

  test("a discourse-kind atom takes its address from its discourse function") {
    functions.foreach { function =>
      val atom = admitted(telling(u1, three, DetailDiscourse.Function(function)))
      assertEquals(atom.kind, DetailContentKind.Discourse)
      assertEquals(atom.address, MemoryAddress.Discourse(function))
      assertEquals(atom.discourse, DetailDiscourse.Function(function))
    }
  }

  test("plain content on a discourse-kind atom is refused") {
    assertEquals(
      refusals(telling(u1, three, DetailDiscourse.Content)),
      List(DetailRefusal.DiscourseKindWithoutFunction(u1))
    )
  }

  test("a repetition on a discourse-kind atom is refused") {
    // The target is lawful for a content atom, so only the kind can refuse it.
    val earlier = repeating(u0, set(span(0, 3)))
    assertEquals(
      admitted(content(u1, DetailContentKind.Event, three, discourse = earlier)).unit,
      u1
    )
    assertEquals(
      refusals(telling(u1, three, earlier)),
      List(DetailRefusal.RepetitionOnDiscourseKind(u1))
    )
  }

  test("an address stated for a discourse-kind atom is refused") {
    val function = InterviewDiscourseFunction.Editorial
    assertEquals(
      refusals(
        content(u1, DetailContentKind.Discourse, three, episode, DetailDiscourse.Function(function))
      ),
      List(DetailRefusal.AddressStatedForDiscourseKind(episode))
    )
    // Even the address the factory would derive is not the caller's to state.
    val derived = MemoryAddress.Discourse(function)
    assertEquals(
      refusals(
        content(u1, DetailContentKind.Discourse, three, derived, DetailDiscourse.Function(function))
      ),
      List(DetailRefusal.AddressStatedForDiscourseKind(derived))
    )
  }

  test("a repetition stated by a DetailId is refused on a content atom") {
    assertEquals(
      refusals(content(u1, DetailContentKind.Event, three, discourse = byId)),
      List(DetailRefusal.RepetitionAssertedById(DetailId.unsafe("detail:1")))
    )
  }

  test("a repetition stated by a DetailId is refused on a discourse-kind atom") {
    assertEquals(
      refusals(telling(u1, three, byId)),
      List(DetailRefusal.RepetitionAssertedById(DetailId.unsafe("detail:1")))
    )
  }

  test("a repetition of strictly earlier words is admitted and held like a support") {
    // An earlier unit.
    val acrossUnits =
      admitted(
        content(u1, DetailContentKind.Event, three, discourse = repeating(u0, set(span(0, 3))))
      )
    assertEquals(acrossUnits.repeats, Some(RepetitionTarget(u0, set(span(0, 3)))))
    // The same unit, wholly before the atom.
    val withinUnit =
      admitted(content(u1, DetailContentKind.Event, five, discourse = repeating(u1, three)))
    assertEquals(withinUnit.discourse, repeating(u1, three))
    // The same unit, in two pieces that both end before the atom begins.
    val twoPieces = set(span(12, 17), span(18, 22))
    assertEquals(
      admitted(
        content(u1, DetailContentKind.Event, five, discourse = repeating(u1, twoPieces))
      ).repeats,
      Some(RepetitionTarget(u1, twoPieces))
    )
    // The same unit, ending exactly where the atom begins: the last admitted position.
    val abutting = admitted(
      content(u1, DetailContentKind.Event, set(span(17, 22)), discourse = repeating(u1, three))
    )
    assertEquals(abutting.repeats, Some(RepetitionTarget(u1, three)))
    // The target is held as the code units it covers, without anchors.
    val split = SpanSet.unsafe(
      SpanRef(Some(SurfaceUnitId.unsafe("s0")), span(12, 15)),
      SpanRef(span(15, 17))
    )
    assertEquals(
      admitted(content(u1, DetailContentKind.Event, five, discourse = repeating(u1, split))),
      withinUnit
    )
    // Unit order decides before offsets: in `reordered`, u0 is earlier and stands later.
    val earlierUnit = admitted(
      content(
        u1,
        DetailContentKind.Event,
        three,
        discourse = repeating(u0, six),
        in = reordered
      )
    )
    assertEquals(earlierUnit.repeats, Some(RepetitionTarget(u0, six)))
  }

  test("a repetition target in a unit the recall inventory lacks is refused") {
    assertEquals(
      refusals(
        content(u1, DetailContentKind.Event, three, discourse = repeating(u9, set(span(0, 3))))
      ),
      List(DetailRefusal.RepetitionTargetUnknownUnit(u9))
    )
  }

  test("an empty repetition target span is refused") {
    // The empty span lies inside u0, so only emptiness can refuse it.
    assertEquals(
      refusals(
        content(u1, DetailContentKind.Event, three, discourse = repeating(u0, set(span(1, 1))))
      ),
      List(DetailRefusal.EmptyRepetitionTarget(u0))
    )
  }

  test("a repetition target outside its unit's own spans is refused") {
    def outside(target: SpanSet, run: TextSpan): Unit =
      assertEquals(
        refusals(content(u1, DetailContentKind.Event, three, discourse = repeating(u0, target))),
        List(DetailRefusal.RepetitionTargetOutsideUnit(u0, run))
      )
    // The word between the pieces of u0, the hull of u0, and words of another unit.
    outside(set(span(4, 7)), span(4, 7))
    outside(set(span(0, 11)), span(0, 11))
    outside(set(span(0, 3), span(11, 12)), span(11, 12))
  }

  test("a repetition of the atom's own support is refused") {
    assertEquals(
      refusals(content(u1, DetailContentKind.Event, three, discourse = repeating(u1, three))),
      List(DetailRefusal.RepetitionOfOwnSupport(u1, u1))
    )
    // The same code units, stated in two pieces.
    assertEquals(
      refusals(
        content(
          u1,
          DetailContentKind.Event,
          three,
          discourse = repeating(u1, set(span(12, 14), span(14, 17)))
        )
      ),
      List(DetailRefusal.RepetitionOfOwnSupport(u1, u1))
    )
  }

  test("a repetition target that shares a code unit with the atom's support is refused") {
    def own(support: SpanSet, target: SpanSet): Unit =
      assertEquals(
        refusals(
          content(u1, DetailContentKind.Event, support, discourse = repeating(u1, target))
        ),
        List(DetailRefusal.RepetitionOfOwnSupport(u1, u1)),
        clue((support, target))
      )
    // The same first offset, with a shorter and with a longer target.
    own(set(span(12, 22)), three)
    own(three, set(span(12, 22)))
    // A target that begins earlier and runs into the atom's words: by many code units, up to the
    // atom's end, and by one code unit.
    own(set(span(18, 27)), set(span(12, 22)))
    own(four, set(span(17, 22)))
    own(four, set(span(12, 19)))
    // A target that begins inside the atom's words and runs past them.
    own(four, set(span(21, 27)))
    // One piece wholly earlier and one piece inside the atom's words.
    own(four, set(span(12, 17), span(20, 21)))
    // Control: one code unit less than `span(12, 19)`, so the target ends where the atom begins.
    val before = set(span(12, 18))
    assertEquals(
      admitted(
        content(u1, DetailContentKind.Event, four, discourse = repeating(u1, before))
      ).repeats,
      Some(RepetitionTarget(u1, before))
    )
  }

  test("a repetition target that shares a code unit with the support is refused across units") {
    def stated(unit: RecallUnitId, support: SpanSet, targetUnit: RecallUnitId, target: SpanSet) =
      content(
        unit,
        DetailContentKind.Event,
        support,
        discourse = repeating(targetUnit, target),
        in = sharing
      )
    def own(support: SpanSet, target: SpanSet): Unit =
      assertEquals(
        refusals(stated(u1, support, u0, target)),
        List(DetailRefusal.RepetitionOfOwnSupport(u1, u0)),
        clue((support, target))
      )
    // In `sharing`, u0 is an earlier unit than u1 and both hold "three". Unit order admits a
    // target in u0, so only the shared code units can refuse these.
    own(three, three)
    own(set(span(12, 22)), set(span(14, 17)))
    own(set(span(16, 22)), three)
    // From the earlier unit towards the later one, the shared code units are what is reported.
    assertEquals(
      refusals(stated(u0, three, u1, three)),
      List(DetailRefusal.RepetitionOfOwnSupport(u0, u1))
    )
    // Control: the same earlier unit and target, and an atom that shares none of its code units.
    assertEquals(
      admitted(stated(u1, four, u0, three)).repeats,
      Some(RepetitionTarget(u0, three))
    )
  }

  private def notEarlier(
      unit: RecallUnitId,
      support: SpanSet,
      targetUnit: RecallUnitId,
      target: SpanSet,
      in: RecallInventory = inventory
  ): Unit =
    val stated = repeating(targetUnit, target)
    assertEquals(
      refusals(content(unit, DetailContentKind.Event, support, discourse = stated, in = in)),
      List(DetailRefusal.RepetitionTargetNotEarlier(unit, targetUnit)),
      clue((unit, support, targetUnit, target))
    )

  test("a repetition target that is not strictly earlier is refused") {
    // The same unit, beginning exactly where the atom ends, and beginning later.
    notEarlier(u1, three, u1, set(span(17, 22)))
    notEarlier(u1, three, u1, four)
    // A later unit.
    notEarlier(u1, three, u2, six)
    // A later unit that stands earlier in the text: in `reordered`, u1 follows u0.
    notEarlier(u0, six, u1, three, reordered)
  }

  test("a repetition target that stands on both sides of the atom is refused") {
    val around = set(span(12, 17), span(23, 27))
    // The target begins before the atom and shares no code unit with it, yet part of it follows.
    notEarlier(u1, four, u1, around)
    // The atom stands on both sides of the target.
    notEarlier(u1, around, u1, four)
    // Control: the earlier piece alone is admitted.
    assertEquals(
      admitted(
        content(u1, DetailContentKind.Event, four, discourse = repeating(u1, three))
      ).repeats,
      Some(RepetitionTarget(u1, three))
    )
  }

  test("independent refusals of an atom are returned together") {
    val all = refusals(
      content(
        u9,
        DetailContentKind.Event,
        set(span(13, 13)),
        MemoryAddress.Discourse(functions.head),
        byId
      )
    )
    assertEquals(all.size, 4)
    assertEquals(
      all.toSet,
      Set[DetailRefusal](
        DetailRefusal.UnknownUnit(u9),
        DetailRefusal.EmptySupport(u9),
        DetailRefusal.DiscourseAddressOnContent(DetailContentKind.Event, functions.head),
        DetailRefusal.RepetitionAssertedById(DetailId.unsafe("detail:1"))
      )
    )
    // The discourse door: the support and the function each report.
    val telling9 = refusals(telling(u9, set(span(13, 13)), DetailDiscourse.Content))
    assertEquals(telling9.size, 3)
    assertEquals(
      telling9.toSet,
      Set[DetailRefusal](
        DetailRefusal.UnknownUnit(u9),
        DetailRefusal.EmptySupport(u9),
        DetailRefusal.DiscourseKindWithoutFunction(u9)
      )
    )
    // Inside a repetition target, an unknown unit and an empty span are both reported.
    val target9 = refusals(
      content(u1, DetailContentKind.Event, three, discourse = repeating(u9, set(span(1, 1))))
    )
    assertEquals(target9.size, 2)
    assertEquals(
      target9.toSet,
      Set[DetailRefusal](
        DetailRefusal.RepetitionTargetUnknownUnit(u9),
        DetailRefusal.EmptyRepetitionTarget(u9)
      )
    )
  }

  test("a dependent check reports only when the checks it depends on pass") {
    val event = DetailContentKind.Event
    // Containment waits for non-empty spans: an empty run hides a run outside the unit.
    assertEquals(
      refusals(content(u1, event, set(span(13, 13), span(28, 31)))),
      List(DetailRefusal.EmptySupport(u1))
    )
    assertEquals(
      refusals(content(u1, event, set(span(28, 31)))),
      List(DetailRefusal.SupportOutsideUnit(u1, span(28, 31)))
    )
    // The same inside a repetition target.
    assertEquals(
      refusals(content(u1, event, three, discourse = repeating(u0, set(span(1, 1), span(4, 7))))),
      List(DetailRefusal.EmptyRepetitionTarget(u0))
    )
    assertEquals(
      refusals(content(u1, event, three, discourse = repeating(u0, set(span(4, 7))))),
      List(DetailRefusal.RepetitionTargetOutsideUnit(u0, span(4, 7)))
    )
    // The order checks wait for the address: a discourse address hides a target in a later unit.
    val later = repeating(u2, six)
    assertEquals(
      refusals(content(u1, event, three, MemoryAddress.Discourse(functions.head), later)),
      List(DetailRefusal.DiscourseAddressOnContent(event, functions.head))
    )
    assertEquals(
      refusals(content(u1, event, three, episode, later)),
      List(DetailRefusal.RepetitionTargetNotEarlier(u1, u2))
    )
    // Shared code units are reported alone, although this target does not end before the atom.
    assertEquals(
      refusals(content(u1, event, three, discourse = repeating(u1, set(span(14, 22))))),
      List(DetailRefusal.RepetitionOfOwnSupport(u1, u1))
    )
  }

  // ---- The inventory ----

  private val eventThree = admitted(content(u1, DetailContentKind.Event, three))
  private val attributeThree = admitted(content(u1, DetailContentKind.Attribute, three))
  private val eventFour = admitted(content(u1, DetailContentKind.Event, four))

  test("an inventory holds its atoms in discourse order whatever order they arrive in") {
    val tellingOne =
      admitted(telling(u0, set(span(0, 3)), DetailDiscourse.Function(functions.head)))
    val eventPieces = admitted(content(u0, DetailContentKind.Event, pieces(0)))
    val eventTwo = admitted(content(u0, DetailContentKind.Event, set(span(8, 11))))
    val eventThreeFour = admitted(content(u1, DetailContentKind.Event, set(span(12, 22))))
    val eventSix = admitted(content(u2, DetailContentKind.Event, six))
    // Unit ordinal; then support, first offset first; then kind as DetailContentKind declares it.
    val ordered = Vector(
      tellingOne,
      eventPieces,
      eventTwo,
      eventThree,
      attributeThree,
      eventThreeFour,
      eventFour,
      eventSix
    )
    val all = Set(u0, u1, u2)
    val forwards = admitted(DetailInventory.of(inventory, all, ordered))
    val backwards = admitted(DetailInventory.of(inventory, all, ordered.reverse))
    assertEquals(forwards.atoms, ordered)
    assertEquals(backwards.atoms, ordered)
    assertEquals(backwards, forwards)
    assertEquals(backwards.hashCode, forwards.hashCode)
    assertEquals(forwards.size, 8)
    assertNotEquals(
      admitted(DetailInventory.of(inventory, all, ordered.drop(1))),
      forwards
    )
  }

  test("no atom found, not inventoried and no such unit are three answers") {
    val some = admitted(DetailInventory.of(inventory, Set(u0, u1), Vector(eventThree)))
    assertEquals(some.units, Vector(u0, u1, u2))
    assertEquals(some.inventoried, Vector(u0, u1))
    assertEquals(some.details(u0), UnitDetails.Inventoried(Vector.empty))
    assertEquals(some.details(u1), UnitDetails.Inventoried(Vector(eventThree)))
    assertEquals(some.details(u2), UnitDetails.NotInventoried)
    assertEquals(some.details(u9), UnitDetails.NoSuchUnit)
    // Inventoried with nothing found is not the same inventory as never inventoried.
    val nothingFound = admitted(DetailInventory.of(inventory, Set(u0, u1, u2), Vector.empty))
    val neverInventoried = admitted(DetailInventory.of(inventory, Set.empty, Vector.empty))
    assertEquals(nothingFound.size, 0)
    assertEquals(neverInventoried.size, 0)
    assertNotEquals(nothingFound, neverInventoried)
    assertEquals(neverInventoried.inventoried, Vector.empty)
  }

  test("an atom is found by its identifier") {
    val held = admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree, eventFour)))
    assertEquals(held.atom(eventThree.id), Some(eventThree))
    assertEquals(held.atom(eventFour.id), Some(eventFour))
    assertEquals(held.atom(attributeThree.id), None)
  }

  test("an exact duplicate is refused") {
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(eventThree, eventFour, eventThree))),
      List(DetailRefusal.DuplicateAtom(eventThree.id))
    )
    // The same unit, kind and support with another address is the same atom stated twice.
    val elsewhere = admitted(content(u1, DetailContentKind.Event, three, MemoryAddress.Unresolved))
    assertNotEquals(elsewhere, eventThree)
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(eventThree, elsewhere))),
      List(DetailRefusal.DuplicateAtom(eventThree.id))
    )
  }

  test("an atom checked against another segmentation is refused") {
    // Another unitization of the same text, whose u1 also contains these words.
    val stranger = admitted(content(u1, DetailContentKind.Event, three, in = resegmented))
    assertNotEquals(stranger.segmentation, inventory.segmentation)
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(stranger))),
      List(DetailRefusal.ForeignAtom(stranger.id))
    )
    // Control: the same statement checked against this segmentation.
    assertEquals(
      admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree))).atoms,
      Vector(eventThree)
    )
  }

  test("atoms checked against two word parsings of one segmentation are the same atoms") {
    // `reparsed` reads the same unitization with another word artifact: another recall inventory.
    assertEquals(reparsed.segmentation, inventory.segmentation)
    assertNotEquals(reparsed.digest, inventory.digest)
    val twin = admitted(content(u1, DetailContentKind.Event, three, in = reparsed))
    assertEquals(twin, eventThree)
    assertEquals(twin.hashCode, eventThree.hashCode)
    // They file into one detail inventory, whichever recall inventory it is built against.
    val fourAgain = admitted(content(u1, DetailContentKind.Event, four, in = reparsed))
    val mixed = admitted(DetailInventory.of(inventory, Set(u1), Vector(twin, eventFour)))
    assertEquals(mixed.atoms, Vector(eventThree, eventFour))
    val other = admitted(DetailInventory.of(reparsed, Set(u1), Vector(eventThree, fourAgain)))
    assertEquals(other, mixed)
    assertEquals(other.hashCode, mixed.hashCode)
    // The same atom from both parsings is one atom stated twice.
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(eventThree, twin))),
      List(DetailRefusal.DuplicateAtom(eventThree.id))
    )
  }

  test("an inventoried unit the recall inventory lacks is refused") {
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1, u9), Vector(eventThree))),
      List(DetailRefusal.UnknownUnit(u9))
    )
  }

  test("an atom in a unit that was not declared inventoried is refused") {
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u0), Vector(eventThree))),
      List(DetailRefusal.UnitNotInventoried(eventThree.id, u1))
    )
  }

  test("independent refusals of an inventory are returned together") {
    val stranger = admitted(content(u1, DetailContentKind.Attribute, three, in = resegmented))
    val eventSix = admitted(content(u2, DetailContentKind.Event, six))
    val all = refusals(
      DetailInventory.of(
        inventory,
        Set(u1, u9),
        Vector(eventThree, stranger, eventSix, eventThree)
      )
    )
    assertEquals(all.size, 4)
    assertEquals(
      all.toSet,
      Set[DetailRefusal](
        DetailRefusal.UnknownUnit(u9),
        DetailRefusal.ForeignAtom(stranger.id),
        DetailRefusal.UnitNotInventoried(eventSix.id, u2),
        DetailRefusal.DuplicateAtom(eventThree.id)
      )
    )
    // An atom of another segmentation is reported only as foreign: its unit was not declared
    // either, and it is stated twice.
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u0), Vector(stranger, stranger))),
      List(DetailRefusal.ForeignAtom(stranger.id), DetailRefusal.ForeignAtom(stranger.id))
    )
  }

  test("an inventory describes every recall inventory that reads its segmentation") {
    val held = admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree)))
    assertEquals(held.segmentation, inventory.segmentation)
    assert(held.describes(inventory))
    assert(held.describes(reparsed))
    assert(!held.describes(resegmented))
  }

  // ---- The derived join from a repetition to the atoms that carry its words ----

  private def repetition(
      support: SpanSet,
      kind: DetailContentKind,
      target: SpanSet
  ): RecallDetailAtom =
    admitted(content(u2, kind, support, discourse = repeating(u1, target)))

  test("repeatedBy joins none, one and several atoms on the repeated words") {
    val several = repetition(six, DetailContentKind.Event, three)
    val one = repetition(seven, DetailContentKind.Event, four)
    val none = repetition(eight, DetailContentKind.Event, five)
    // The space between "three" and "four" touches both atoms and shares no code unit with them.
    val touching = repetition(six, DetailContentKind.Attribute, set(span(17, 18)))
    val wide = repetition(seven, DetailContentKind.Attribute, set(span(12, 22)))
    val held = admitted(
      DetailInventory.of(
        inventory,
        Set(u1, u2),
        Vector(eventThree, attributeThree, eventFour, several, one, none, touching, wide)
      )
    )
    assertEquals(held.repeatedBy(none), RepeatedAtoms.Joined(Vector.empty))
    assertEquals(held.repeatedBy(touching), RepeatedAtoms.Joined(Vector.empty))
    assertEquals(held.repeatedBy(one), RepeatedAtoms.Joined(Vector(eventFour)))
    assertEquals(held.repeatedBy(several), RepeatedAtoms.Joined(Vector(eventThree, attributeThree)))
    assertEquals(
      held.repeatedBy(wide),
      RepeatedAtoms.Joined(Vector(eventThree, attributeThree, eventFour))
    )
  }

  test("repeatedBy joins atoms of the atom's own unit that stand before it") {
    // The target is in u1, like the atom, and ends before the atom begins. The atom is filed in
    // the unit that is searched and is not among the atoms found.
    val within = admitted(
      content(u1, DetailContentKind.Event, five, discourse = repeating(u1, set(span(12, 22))))
    )
    val held =
      admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree, eventFour, within)))
    assertEquals(held.repeatedBy(within), RepeatedAtoms.Joined(Vector(eventThree, eventFour)))
  }

  test("repeatedBy keeps not inventoried, not a repetition and not held apart") {
    val repeated = repetition(six, DetailContentKind.Event, three)
    val plain = admitted(content(u2, DetailContentKind.Event, seven))
    // u1, where the repeated words are, was not inventoried: nothing is known, not nothing found.
    val partial = admitted(DetailInventory.of(inventory, Set(u2), Vector(repeated, plain)))
    assertEquals(partial.repeatedBy(repeated), RepeatedAtoms.TargetNotInventoried(u1))
    assertEquals(partial.repeatedBy(plain), RepeatedAtoms.NotARepetition)
    // An atom this inventory does not hold.
    val absent = repetition(eight, DetailContentKind.Event, three)
    assertEquals(partial.repeatedBy(absent), RepeatedAtoms.NotHeld)
    // The identifier of a held atom with another address is another atom, and it is not held.
    val elsewhere = admitted(
      content(u2, DetailContentKind.Event, six, MemoryAddress.Unresolved, repeating(u1, three))
    )
    assertEquals(elsewhere.id, repeated.id)
    assertEquals(partial.repeatedBy(elsewhere), RepeatedAtoms.NotHeld)
    // A twin checked against another word parsing of the segmentation is the held atom itself.
    val twin = admitted(
      content(u2, DetailContentKind.Event, six, discourse = repeating(u1, three), in = reparsed)
    )
    assertEquals(twin, repeated)
    assertEquals(partial.repeatedBy(twin), RepeatedAtoms.TargetNotInventoried(u1))
  }
