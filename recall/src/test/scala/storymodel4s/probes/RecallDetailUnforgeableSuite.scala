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
  private def recall(extents: Vector[SpanSet], artifact: String): RecallInventory =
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
      .of(graph, words, WordIdPolicy.inputArtifact(Checksum.ofText(artifact)))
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
  private val contentKinds = DetailKind.values.toVector.filterNot(_ == DetailKind.Discourse)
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
      kind: DetailKind,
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; (i: RecallInventory, u: RecallUnitId, s: SpanSet) => (RecallDetailAtom.content(i, u, DetailKind.Event, s, MemoryAddress.Unresolved, DetailDiscourse.Content), RecallDetailAtom.discourse(i, u, s, DetailDiscourse.Function(InterviewDiscourseFunction.Editorial)))"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => (a.id, a.recallInventory, a.unit, a.kind, a.support, a.address, a.discourse, a.start, a.repeats)"""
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory, a: RecallDetailAtom) => (d.recallInventory, d.segmentation, d.units, d.inventoried, d.details(a.unit), d.atoms, d.atom(a.id), d.size, d.repeatedBy(a))"""
      ),
      Nil
    )
  }

  test("a detail atom cannot be built with new") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new RecallDetailAtom(??? : DetailId, ??? : Checksum, ??? : RecallUnitId, DetailKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content)"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail atom has no apply") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallDetailAtom(??? : DetailId, ??? : Checksum, ??? : RecallUnitId, DetailKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content)"""
      ),
      "does not take parameters"
    )
  }

  test("a detail atom has no copy") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => a.copy(kind = DetailKind.Discourse)"""
      ),
      "copy is not a member"
    )
  }

  test("a detail atom has no fromProduct") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallDetailAtom.fromProduct((??? : DetailId, ??? : Checksum, ??? : RecallUnitId, DetailKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content))"""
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; new RecallDetailAtom(??? : DetailId, ??? : Checksum, ??? : RecallUnitId, DetailKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content) {}"""
      ),
      "final"
    )
  }

  test("a detail inventory cannot be built with new") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new DetailInventory(??? : Checksum, ??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]])"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail inventory has no apply") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; DetailInventory(??? : Checksum, ??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]])"""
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; DetailInventory.fromProduct((??? : Checksum, ??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]]))"""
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d match { case DetailInventory(_, _, units, _) => units }"""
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
        """import storymodel4s.recall.*; import storymodel4s.core.*; new DetailInventory(??? : Checksum, ??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]]) {}"""
      ),
      "final"
    )
  }

  // ---- The atom factories ----

  test("a content atom records its unit, kind, support, address and discourse function") {
    val atom = admitted(
      content(
        u1,
        DetailKind.Spatial,
        three,
        MemoryAddress.GeneralKnowledge,
        DetailDiscourse.Function(InterviewDiscourseFunction.Inference)
      )
    )
    assertEquals(atom.unit, u1)
    assertEquals(atom.kind, DetailKind.Spatial)
    assertEquals(atom.support, three)
    assertEquals(atom.start, 12)
    assertEquals(atom.address, MemoryAddress.GeneralKnowledge)
    assertEquals(atom.discourse, DetailDiscourse.Function(InterviewDiscourseFunction.Inference))
    assertEquals(atom.repeats, None)
    assertEquals(atom.recallInventory, inventory.digest)
  }

  test("two kinds on one span are both admitted and get different identifiers") {
    val event = admitted(content(u1, DetailKind.Event, three))
    val attribute = admitted(content(u1, DetailKind.Attribute, three))
    assertEquals(event.support, attribute.support)
    assertNotEquals(event.id, attribute.id)
    val both = admitted(DetailInventory.of(inventory, Set(u1), Vector(event, attribute)))
    assertEquals(both.atoms, Vector(event, attribute))
  }

  test("an identifier is derived from the segmentation, the unit, the kind and the support") {
    val atom = admitted(content(u1, DetailKind.Event, three))
    // Pinned so that JVM, Scala.js and Native are held to one derivation.
    assertEquals(
      atom.id.value,
      "detail:22fa9f11b53df2483ac731826e2761ce3a715e24f3f089293989f3b893b5a5d8"
    )
    // Not from the address, the discourse function or the word parsing.
    val elsewhere = admitted(
      content(
        u1,
        DetailKind.Event,
        three,
        MemoryAddress.Unresolved,
        DetailDiscourse.Function(InterviewDiscourseFunction.Editorial)
      )
    )
    assertEquals(elsewhere.id, atom.id)
    assertEquals(admitted(content(u1, DetailKind.Event, three, in = reparsed)).id, atom.id)
    // From each of the four parts.
    assertNotEquals(admitted(content(u1, DetailKind.Event, four)).id, atom.id)
    assertNotEquals(admitted(content(u1, DetailKind.Temporal, three)).id, atom.id)
    val one = set(span(0, 3))
    assertNotEquals(
      admitted(content(u0, DetailKind.Event, one, in = resegmented)).id,
      admitted(content(u0, DetailKind.Event, one)).id
    )
    assertNotEquals(
      admitted(content(u1, DetailKind.Event, three, in = resegmented)).id,
      atom.id
    )
  }

  test("a support is held as the code units it covers") {
    val whole = admitted(content(u1, DetailKind.Event, set(span(12, 22))))
    val abutting = admitted(content(u1, DetailKind.Event, set(span(12, 17), span(17, 22))))
    val overlapping = admitted(content(u1, DetailKind.Event, set(span(12, 20), span(15, 22))))
    val anchored = admitted(
      content(
        u1,
        DetailKind.Event,
        SpanSet.unsafe(SpanRef(Some(SurfaceUnitId.unsafe("s0")), span(12, 22)))
      )
    )
    Vector(abutting, overlapping, anchored).foreach { other =>
      assertEquals(other.support, set(span(12, 22)))
      assertEquals(other, whole)
      assertEquals(other.hashCode, whole.hashCode)
    }
    // Runs that neither touch nor overlap stay apart.
    val apart = admitted(content(u1, DetailKind.Event, set(span(12, 17), span(18, 22))))
    assertEquals(apart.support, set(span(12, 17), span(18, 22)))
    assertNotEquals(apart.id, whole.id)
  }

  test("a unit the recall inventory lacks is refused") {
    assertEquals(
      refusals(content(u9, DetailKind.Event, three)),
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
      refusals(content(u1, DetailKind.Event, set(span(13, 13)))),
      List(DetailRefusal.EmptySupport(u1))
    )
    assertEquals(
      refusals(content(u1, DetailKind.Event, set(span(12, 17), span(20, 20)))),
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
        refusals(content(unit, DetailKind.Event, support)),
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
    assertEquals(admitted(content(u1, DetailKind.Event, pieces(1))).support, pieces(1))
    assertEquals(admitted(content(u0, DetailKind.Event, pieces(0))).support, pieces(0))
    assertEquals(admitted(content(u1, DetailKind.Event, set(span(26, 27)))).start, 26)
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
      assertEquals(atom.kind, DetailKind.Discourse)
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
    assertEquals(admitted(content(u1, DetailKind.Event, three, discourse = earlier)).unit, u1)
    assertEquals(
      refusals(telling(u1, three, earlier)),
      List(DetailRefusal.RepetitionOnDiscourseKind(u1))
    )
  }

  test("an address stated for a discourse-kind atom is refused") {
    val function = InterviewDiscourseFunction.Editorial
    assertEquals(
      refusals(
        content(u1, DetailKind.Discourse, three, episode, DetailDiscourse.Function(function))
      ),
      List(DetailRefusal.AddressStatedForDiscourseKind(episode))
    )
    // Even the address the factory would derive is not the caller's to state.
    val derived = MemoryAddress.Discourse(function)
    assertEquals(
      refusals(
        content(u1, DetailKind.Discourse, three, derived, DetailDiscourse.Function(function))
      ),
      List(DetailRefusal.AddressStatedForDiscourseKind(derived))
    )
  }

  test("a repetition stated by a DetailId is refused on a content atom") {
    assertEquals(
      refusals(content(u1, DetailKind.Event, three, discourse = byId)),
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
      admitted(content(u1, DetailKind.Event, three, discourse = repeating(u0, set(span(0, 3)))))
    assertEquals(acrossUnits.repeats, Some(RepetitionTarget(u0, set(span(0, 3)))))
    // The same unit, beginning at a smaller offset.
    val withinUnit = admitted(content(u1, DetailKind.Event, five, discourse = repeating(u1, three)))
    assertEquals(withinUnit.discourse, repeating(u1, three))
    // A smaller offset decides even when the target runs into the atom's own words.
    val running = admitted(
      content(u1, DetailKind.Event, set(span(18, 27)), discourse = repeating(u1, set(span(12, 22))))
    )
    assertEquals(running.repeats, Some(RepetitionTarget(u1, set(span(12, 22)))))
    // The target is held as the code units it covers, without anchors.
    val split = SpanSet.unsafe(
      SpanRef(Some(SurfaceUnitId.unsafe("s0")), span(12, 15)),
      SpanRef(span(15, 17))
    )
    assertEquals(
      admitted(content(u1, DetailKind.Event, five, discourse = repeating(u1, split))),
      withinUnit
    )
    // Unit order decides before offsets: in `reordered`, u0 is earlier and stands later.
    val earlierUnit = admitted(
      content(
        u1,
        DetailKind.Event,
        three,
        discourse = repeating(u0, six),
        in = reordered
      )
    )
    assertEquals(earlierUnit.repeats, Some(RepetitionTarget(u0, six)))
  }

  test("a repetition target in a unit the recall inventory lacks is refused") {
    assertEquals(
      refusals(content(u1, DetailKind.Event, three, discourse = repeating(u9, set(span(0, 3))))),
      List(DetailRefusal.RepetitionTargetUnknownUnit(u9))
    )
  }

  test("an empty repetition target span is refused") {
    // The empty span lies inside u0, so only emptiness can refuse it.
    assertEquals(
      refusals(content(u1, DetailKind.Event, three, discourse = repeating(u0, set(span(1, 1))))),
      List(DetailRefusal.EmptyRepetitionTarget(u0))
    )
  }

  test("a repetition target outside its unit's own spans is refused") {
    def outside(target: SpanSet, run: TextSpan): Unit =
      assertEquals(
        refusals(content(u1, DetailKind.Event, three, discourse = repeating(u0, target))),
        List(DetailRefusal.RepetitionTargetOutsideUnit(u0, run))
      )
    // The word between the pieces of u0, the hull of u0, and words of another unit.
    outside(set(span(4, 7)), span(4, 7))
    outside(set(span(0, 11)), span(0, 11))
    outside(set(span(0, 3), span(11, 12)), span(11, 12))
  }

  test("a repetition of the atom's own support is refused") {
    assertEquals(
      refusals(content(u1, DetailKind.Event, three, discourse = repeating(u1, three))),
      List(DetailRefusal.RepetitionOfOwnSupport(u1))
    )
    // The same code units, stated in two pieces.
    assertEquals(
      refusals(
        content(
          u1,
          DetailKind.Event,
          three,
          discourse = repeating(u1, set(span(12, 14), span(14, 17)))
        )
      ),
      List(DetailRefusal.RepetitionOfOwnSupport(u1))
    )
  }

  test("a repetition target that is not strictly earlier is refused") {
    def late(
        unit: RecallUnitId,
        support: SpanSet,
        targetUnit: RecallUnitId,
        target: SpanSet,
        in: RecallInventory = inventory
    ): Unit =
      val stated = repeating(targetUnit, target)
      assertEquals(
        refusals(content(unit, DetailKind.Event, support, discourse = stated, in = in)),
        List(DetailRefusal.RepetitionTargetNotEarlier(unit, targetUnit))
      )
    // The same unit and the same first offset, with a shorter and with a longer target.
    late(u1, set(span(12, 22)), u1, three)
    late(u1, three, u1, set(span(12, 22)))
    // The same unit, beginning later.
    late(u1, three, u1, four)
    // A later unit.
    late(u1, three, u2, six)
    // A later unit that stands earlier in the text: in `reordered`, u1 follows u0.
    late(u0, six, u1, three, reordered)
  }

  test("every refusal that applies to an atom is returned") {
    val all = refusals(
      content(
        u9,
        DetailKind.Event,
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
        DetailRefusal.DiscourseAddressOnContent(DetailKind.Event, functions.head),
        DetailRefusal.RepetitionAssertedById(DetailId.unsafe("detail:1"))
      )
    )
  }

  // ---- The inventory ----

  private val eventThree = admitted(content(u1, DetailKind.Event, three))
  private val attributeThree = admitted(content(u1, DetailKind.Attribute, three))
  private val eventFour = admitted(content(u1, DetailKind.Event, four))

  test("an inventory holds its atoms in discourse order whatever order they arrive in") {
    val tellingOne =
      admitted(telling(u0, set(span(0, 3)), DetailDiscourse.Function(functions.head)))
    val eventPieces = admitted(content(u0, DetailKind.Event, pieces(0)))
    val eventTwo = admitted(content(u0, DetailKind.Event, set(span(8, 11))))
    val eventThreeFour = admitted(content(u1, DetailKind.Event, set(span(12, 22))))
    val eventSix = admitted(content(u2, DetailKind.Event, six))
    // Unit ordinal; then support, first offset first; then kind as DetailKind declares it.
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
    val elsewhere = admitted(content(u1, DetailKind.Event, three, MemoryAddress.Unresolved))
    assertNotEquals(elsewhere, eventThree)
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(eventThree, elsewhere))),
      List(DetailRefusal.DuplicateAtom(eventThree.id))
    )
  }

  test("an atom checked against another recall inventory is refused") {
    // The same statement against the same unitization read with another word artifact.
    val twin = admitted(content(u1, DetailKind.Event, three, in = reparsed))
    assertEquals(twin.id, eventThree.id)
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(twin))),
      List(DetailRefusal.ForeignAtom(twin.id))
    )
    // Against another unitization, whose u1 also contains these words.
    val stranger = admitted(content(u1, DetailKind.Event, three, in = resegmented))
    assertEquals(
      refusals(DetailInventory.of(inventory, Set(u1), Vector(stranger))),
      List(DetailRefusal.ForeignAtom(stranger.id))
    )
    assertEquals(
      admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree))).atoms,
      Vector(eventThree)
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

  test("every refusal that applies to an inventory is returned") {
    val twin = admitted(content(u1, DetailKind.Attribute, three, in = reparsed))
    val eventSix = admitted(content(u2, DetailKind.Event, six))
    val all = refusals(
      DetailInventory.of(inventory, Set(u1, u9), Vector(eventThree, twin, eventSix, eventThree))
    )
    assertEquals(all.size, 4)
    assertEquals(
      all.toSet,
      Set[DetailRefusal](
        DetailRefusal.UnknownUnit(u9),
        DetailRefusal.ForeignAtom(twin.id),
        DetailRefusal.UnitNotInventoried(eventSix.id, u2),
        DetailRefusal.DuplicateAtom(eventThree.id)
      )
    )
  }

  test("an inventory describes exactly the recall inventory it was built against") {
    val held = admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree)))
    assertEquals(held.recallInventory, inventory.digest)
    assertEquals(held.segmentation, inventory.segmentation)
    assert(held.describes(inventory))
    assert(!held.describes(reparsed))
    assert(!held.describes(resegmented))
  }

  // ---- The derived join from a repetition to the atoms that carry its words ----

  private def repetition(support: SpanSet, kind: DetailKind, target: SpanSet): RecallDetailAtom =
    admitted(content(u2, kind, support, discourse = repeating(u1, target)))

  test("repeatedBy joins none, one and several atoms on the repeated words") {
    val several = repetition(six, DetailKind.Event, three)
    val one = repetition(seven, DetailKind.Event, four)
    val none = repetition(eight, DetailKind.Event, five)
    // The space between "three" and "four" touches both atoms and shares no code unit with them.
    val touching = repetition(six, DetailKind.Attribute, set(span(17, 18)))
    val wide = repetition(seven, DetailKind.Attribute, set(span(12, 22)))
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

  test("repeatedBy does not join an atom to itself") {
    // The target begins earlier in u1 and runs into the atom's own words.
    val running = admitted(
      content(u1, DetailKind.Event, set(span(18, 27)), discourse = repeating(u1, set(span(12, 22))))
    )
    val held =
      admitted(DetailInventory.of(inventory, Set(u1), Vector(eventThree, eventFour, running)))
    assertEquals(held.repeatedBy(running), RepeatedAtoms.Joined(Vector(eventThree, eventFour)))
  }

  test("repeatedBy keeps not inventoried, not a repetition and not held apart") {
    val repeated = repetition(six, DetailKind.Event, three)
    val plain = admitted(content(u2, DetailKind.Event, seven))
    // u1, where the repeated words are, was not inventoried: nothing is known, not nothing found.
    val partial = admitted(DetailInventory.of(inventory, Set(u2), Vector(repeated, plain)))
    assertEquals(partial.repeatedBy(repeated), RepeatedAtoms.TargetNotInventoried(u1))
    assertEquals(partial.repeatedBy(plain), RepeatedAtoms.NotARepetition)
    // An atom this inventory does not hold, and a twin of a held atom from another inventory.
    val absent = repetition(eight, DetailKind.Event, three)
    assertEquals(partial.repeatedBy(absent), RepeatedAtoms.NotHeld)
    val twin =
      admitted(content(u2, DetailKind.Event, six, discourse = repeating(u1, three), in = reparsed))
    assertEquals(twin.id, repeated.id)
    assertEquals(partial.repeatedBy(twin), RepeatedAtoms.NotHeld)
  }
