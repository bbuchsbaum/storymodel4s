package storymodel4s.codec

import cats.data.NonEmptyVector
import munit.ScalaCheckSuite
import org.scalacheck.Gen
import org.scalacheck.Prop.forAll
import storymodel4s.core.*
import storymodel4s.core.detail.RecallUnitId
import storymodel4s.features.*
import FeatureCodecs.given
import CanonicalPrimitives.given

/** Wire form of `features` targets and recipes: every `FeatureTarget` case (including the
  * surface-unit case of ADR 0002 §9 checkpoint 2) and the optional narrative-window slot of a
  * derivation round-trip, and a recipe keeps its `derivationId` across the round trip.
  */
class FeaturesCodecSuite extends ScalaCheckSuite:

  test(
    "Estimate has a distinct ineligible tag and preserves historical observed and missing bytes"
  ) {
    val observed: Estimate[Double] = Estimate.observed(0.0)
    val missing: Estimate[Double] = Estimate.missing(MissingReason.Excluded)
    val absent: Estimate[Double] = Estimate.Ineligible
    assertEquals(Canonical.encode(observed), """{"observed":"0x0000000000000000"}""")
    assertEquals(Canonical.encode(missing), """{"missing":"Excluded"}""")
    assertEquals(Canonical.encode(absent), """{"ineligible":true}""")
    Vector(observed, missing, absent).foreach(e =>
      assertEquals(Canonical.decode[Estimate[Double]](Canonical.encode(e)), Right(e))
    )
    Vector(
      """{"ineligible":false}""",
      """{"ineligible":true,"observed":0}""",
      """{"ineligible":true,"missing":"Excluded"}""",
      """{"observed":0,"missing":"Excluded"}"""
    ).foreach(text => assert(Canonical.decode[Estimate[Double]](text).isLeft, text))
  }

  private val validId: Gen[String] =
    Gen.nonEmptyListOf(Gen.oneOf(Gen.alphaNumChar, Gen.oneOf(':', '-', '_'))).map(_.mkString)

  private val featureTarget: Gen[FeatureTarget] = Gen.oneOf(
    Gen.chooseNum(0, 5000).map(i => FeatureTarget.Token(TokenIndex.unsafe(i))),
    validId.map(s => FeatureTarget.Sentence(SurfaceUnitId.unsafe(s))),
    validId.map(s => FeatureTarget.Situation(SituationId.unsafe(s))),
    validId.map(s => FeatureTarget.Segment(SegmentId.unsafe(s))),
    validId.map(s => FeatureTarget.Boundary(SurfaceUnitId.unsafe(s))),
    validId.map(s => FeatureTarget.Turn(TurnId.unsafe(s))),
    for
      a <- Gen.chooseNum(0, 5000)
      n <- Gen.chooseNum(0, 100)
    yield FeatureTarget.Window(TokenRange.unsafe(a, a + n)),
    validId.map(s => FeatureTarget.SurfaceUnit(SurfaceUnitId.unsafe(s))),
    validId.map(s => FeatureTarget.RecallUnit(RecallUnitId.unsafe(s))),
    validId.map(s => FeatureTarget.DetailAtom(DetailId.unsafe(s))),
    validId.map(s => FeatureTarget.SourceRow(SourceRowId.unsafe(s)))
  )

  private val narrativePlan: Gen[NarrativeWindowPlan] =
    Gen.chooseNum(0, 12).flatMap(h => NarrativeWindowPlan.of(h).fold(_ => Gen.fail, Gen.const))

  private val reducer: Gen[ScalarReducer] = Gen.oneOf(
    ScalarReducer.Mean,
    ScalarReducer.Sum,
    ScalarReducer.WeightedMean,
    ScalarReducer.Kernel(KernelShape.Gaussian(1.5)),
    ScalarReducer.Kernel(KernelShape.Rectangular(0.0))
  )

  private val derivation: Gen[FeatureDerivation] = for
    in <- validId.map(FeatureSpaceId.unsafe)
    // a recipe slides over at most one axis
    (w, nw) <- Gen.oneOf(
      Gen.const((None, None)),
      Gen
        .oneOf(WindowPlan.words(20, 5), WindowPlan.sentences(1, 1), WindowPlan.tokens(3, 1))
        .map(p => (Some(p), None)),
      narrativePlan.map(p => (None, Some(p)))
    )
    red <- reducer
    miss <- Gen.oneOf(
      MissingValuePolicy.IgnoreMissing,
      MissingValuePolicy.Fail,
      MissingValuePolicy.RequireMinCoverage(0.25)
    )
    norm <- Gen.option(Gen.oneOf(NormalizationPolicy.UnitLength, NormalizationPolicy.ZScore("pop")))
    el <- Gen.oneOf(Eligibility.values.toSeq)
    tf <- Gen.option(Gen.oneOf(TargetFamily.values.toSeq))
  yield FeatureDerivation.unsafe(
    NonEmptyVector.one(in),
    w,
    red.id,
    red.weighting,
    miss,
    norm,
    "codec-test",
    el,
    tf,
    nw
  )

  property("FeatureTarget: decode(encode(t)) == t for every case") {
    forAll(featureTarget) { t =>
      assertEquals(Canonical.decode[FeatureTarget](Canonical.encode(t)), Right(t))
    }
  }

  test("detail targets have distinct tags, with checked identifiers") {
    val targets = Vector[FeatureTarget](
      FeatureTarget.RecallUnit(RecallUnitId.unsafe("x")),
      FeatureTarget.DetailAtom(DetailId.unsafe("x")),
      FeatureTarget.SourceRow(SourceRowId.unsafe("x"))
    )
    assertEquals(targets.map(Canonical.encode(_)).distinct.size, 3)
    targets.foreach { t =>
      val wire = Canonical.encode(t)
      assertEquals(Canonical.decode[FeatureTarget](wire), Right(t))
      assert(Canonical.decode[FeatureTarget](wire.replace("\"x\"", "\" \"")).isLeft)
    }
  }

  property("FeatureTarget: canonical form is a fixed point") {
    forAll(featureTarget)(t => Canonical.isFixedPoint(t))
  }

  test("SurfaceUnit carries the wire tag \"SurfaceUnit\"; unknown tags are rejected") {
    val t = FeatureTarget.SurfaceUnit(SurfaceUnitId.unsafe("s:p0"))
    val text = """{"type":"SurfaceUnit","unit":"s:p0"}"""
    assertEquals(Canonical.encode(t), text)
    assertEquals(Canonical.decode[FeatureTarget](text), Right(t))
    assert(Canonical.decode[FeatureTarget]("""{"type":"Unit","unit":"s:p0"}""").isLeft)
    assert(Canonical.decode[FeatureTarget]("""{"type":"SurfaceUnit","unit":"a b"}""").isLeft)
    // the sentence case is unchanged and distinct on the wire
    assertEquals(
      Canonical.encode(FeatureTarget.Sentence(SurfaceUnitId.unsafe("s:p0"))),
      """{"type":"Sentence","unit":"s:p0"}"""
    )
    assertEquals(
      Canonical.decode[TargetFamily]("\"SurfaceUnit\""),
      Right(TargetFamily.SurfaceUnit)
    )
  }

  test("a custom missing reason preserves its namespace and label") {
    val reason = MissingReason.Custom("storymodel4s.interview.specificity", "unclassified")
    val json =
      """{"label":"unclassified","namespace":"storymodel4s.interview.specificity","type":"Custom"}"""
    assertEquals(Canonical.encode(reason), json)
    assertEquals(Canonical.decode[MissingReason](json), Right(reason))
  }

  test("BasisId and basis-bearing provenance round-trip; an absent legacy field is None") {
    val basis = BasisId
      .of(
        TargetFamily.Situation,
        Vector(
          FeatureTarget.Situation(SituationId.unsafe("alpha")),
          FeatureTarget.Situation(SituationId.unsafe("beta"))
        )
      )
      .toOption
      .get
    assertEquals(Canonical.decode[BasisId](Canonical.encode(basis)), Right(basis))
    assert(Canonical.isFixedPoint(basis))

    val provenance = TrackProvenance(
      Provenance.deterministic("basis-codec", Checksum.ofText("receipt")),
      None,
      Some(basis)
    )
    assertEquals(
      Canonical.decode[TrackProvenance](Canonical.encode(provenance)),
      Right(provenance)
    )
    val legacy = provenance.copy(basisId = None)
    val legacyJson = Canonical.encode(legacy)
    assert(!legacyJson.contains("basisId"))
    assertEquals(Canonical.decode[TrackProvenance](legacyJson), Right(legacy))
  }

  test("FeatureTrack decoding rejects a basis that does not match its output space") {
    val derivation = FeatureDerivation.unsafe(
      NonEmptyVector.one(FeatureSpaceId.unsafe("raw.demo")),
      None,
      ScalarReducer.Mean.id,
      WeightingPolicy.Uniform,
      MissingValuePolicy.IgnoreMissing,
      None,
      "basis-codec",
      targetFamily = Some(TargetFamily.Situation)
    )
    val basis = BasisId
      .of(
        TargetFamily.Situation,
        Vector(FeatureTarget.Situation(SituationId.unsafe("alpha")))
      )
      .toOption
      .get
    val space: FeatureSpace[Double] = FeatureSpace(
      derivation.outputSpaceId,
      "deliberately mismatched basis output",
      FeatureValueSchema.Scalar(None),
      None,
      Fingerprint.unsafe("codec:basis:1"),
      normalized = false
    )
    val invalid: FeatureTrack[FeatureTarget, Double] = FeatureTrack(
      space,
      Vector.empty,
      Some(derivation),
      TrackProvenance(
        Provenance.deterministic("basis-codec", Checksum.ofText("receipt")),
        None,
        Some(basis)
      )
    )
    assert(Canonical.decode[FeatureTrack[FeatureTarget, Double]](Canonical.encode(invalid)).isLeft)
  }

  property("NarrativeWindowPlan round-trips; a negative half-width is refused") {
    forAll(narrativePlan) { p =>
      assertEquals(Canonical.decode[NarrativeWindowPlan](Canonical.encode(p)), Right(p))
      assert(Canonical.isFixedPoint(p))
    }
  }

  test("NarrativeWindowPlan decodes through the checked constructor") {
    assertEquals(Canonical.encode(NarrativeWindowPlan.perUnit), """{"halfWidth":0}""")
    assert(Canonical.decode[NarrativeWindowPlan]("""{"halfWidth":-1}""").isLeft)
    assert(Canonical.decode[NarrativeWindowPlan]("""{}""").isLeft)
  }

  test("MissingValuePolicy: a coverage floor off the wire must be finite and in [0, 1]") {
    // bd-01M19NYZT593MXWEERP80RHY8J: the only untrusted-input path to a floor that never excludes.
    def floor(json: String) =
      Canonical.decode[MissingValuePolicy](s"""{"type":"RequireMinCoverage","fraction":$json}""")
    assertEquals(floor("0.25"), Right(MissingValuePolicy.RequireMinCoverage(0.25)))
    assertEquals(floor("0"), Right(MissingValuePolicy.RequireMinCoverage(0.0)))
    assertEquals(floor("1"), Right(MissingValuePolicy.RequireMinCoverage(1.0)))
    def refusedByGuard(
        r: Either[CodecError, MissingValuePolicy]
    ): Either[Boolean, MissingValuePolicy] =
      r.left.map(_.toString.contains("RequireMinCoverage fraction must be finite in [0, 1]"))
    // Range half: plain JSON numbers reach the guard, so the refusal must be the guard's own.
    Vector("-0.5", "-1e-9", "1.0000000001", "1.5").foreach { j =>
      assertEquals(
        refusedByGuard(floor(j)),
        Left(true),
        s"fraction $j was not refused by the guard"
      )
    }
    // Finiteness half: the canonical wire spells a Double as 0x + 16 hex digits, so a JSON
    // "NaN" string is refused as a bad double with or without the guard and proves nothing. The
    // attack string is what the encoder itself emits for a NaN or infinite floor.
    Vector(Double.NaN, Double.PositiveInfinity, Double.NegativeInfinity).foreach { f =>
      val wire = Canonical.encode(MissingValuePolicy.RequireMinCoverage(f))
      assertEquals(
        refusedByGuard(Canonical.decode[MissingValuePolicy](wire)),
        Left(true),
        s"encoder-emitted floor $f ($wire) was not refused by the guard"
      )
    }
    Vector("\"0x7ff8000000000000\"", "\"0x7ff0000000000000\"", "\"0xfff0000000000000\"").foreach {
      j => assertEquals(refusedByGuard(floor(j)), Left(true), s"hex floor $j was not refused")
    }
  }

  test("FeatureValueSchema: a vector dimension off the wire must be positive") {
    def dim(d: Int) = Canonical.decode[FeatureValueSchema](s"""{"type":"Vector","dimension":$d}""")
    assertEquals(dim(3), Right(FeatureValueSchema.Vector(3)))
    Vector(0, -1).foreach { d =>
      assertEquals(
        dim(d).left.map(_.toString.contains(s"non-positive vector dimension $d")),
        Left(true),
        s"dimension $d was not refused by the guard"
      )
    }
  }

  property("FeatureDerivation round-trips with and without a narrative window, id preserved") {
    forAll(derivation) { d =>
      val back = Canonical.decode[FeatureDerivation](Canonical.encode(d))
      assertEquals(back, Right(d))
      assertEquals(back.map(_.derivationId), Right(d.derivationId))
      assertEquals(back.map(_.canonicalString), Right(d.canonicalString))
      assert(Canonical.isFixedPoint(d))
    }
  }

  test("a recipe without a narrative window has no such key; an absent key decodes to None") {
    val d = FeatureDerivation.unsafe(
      NonEmptyVector.one(FeatureSpaceId.unsafe("imageability.demo")),
      Some(WindowPlan.words(20, 5)),
      ScalarReducer.Mean.id,
      ScalarReducer.Mean.weighting,
      MissingValuePolicy.IgnoreMissing,
      None,
      "codec-test"
    )
    val text = Canonical.encode(d)
    assert(!text.contains("narrativeWindow"))
    assertEquals(Canonical.decode[FeatureDerivation](text).map(_.narrativeWindow), Right(None))
    val withPlan = FeatureDerivation.unsafe(
      d.inputs,
      None,
      d.reducer,
      d.weighting,
      d.missing,
      d.normalization,
      d.implementationVersion,
      d.eligibility,
      d.targetFamily,
      NarrativeWindowPlan.of(2).toOption
    )
    val planText = Canonical.encode(withPlan)
    assert(planText.contains(""""narrativeWindow":{"halfWidth":2}"""))
    assertEquals(Canonical.decode[FeatureDerivation](planText), Right(withPlan))
  }

  test("a document carrying both a surface and a narrative window is a typed decode error") {
    val valid = FeatureDerivation.unsafe(
      NonEmptyVector.one(FeatureSpaceId.unsafe("imageability.demo")),
      Some(WindowPlan.words(20, 5)),
      ScalarReducer.Mean.id,
      ScalarReducer.Mean.weighting,
      MissingValuePolicy.IgnoreMissing,
      None,
      "codec-test"
    )
    val both = io.circe.parser
      .parse(Canonical.encode(valid))
      .toOption
      .get
      .mapObject(
        _.add("narrativeWindow", io.circe.Json.obj("halfWidth" -> io.circe.Json.fromInt(1)))
      )
    Canonical.decodeJson[FeatureDerivation](both) match
      case Left(e)  => assert(e.toString.contains("narrative window"), e.toString)
      case Right(d) => fail(s"decoded an invalid recipe: $d")
  }

  test("accepted canonical text is a fixed point: encode(decode(json)) == json") {
    val json =
      """{"eligibility":"LexicalTokens","implementationVersion":"narrative-windowed-1",""" +
        """"inputs":["imageability.demo"],"missing":"IgnoreMissing",""" +
        """"narrativeWindow":{"halfWidth":1},"reducer":"mean","targetFamily":"Situation",""" +
        """"weighting":"Uniform"}"""
    Canonical.decode[FeatureDerivation](json) match
      case Right(d) => assertEquals(Canonical.encode(d), json)
      case Left(e)  => fail(s"accepted json did not decode: $e")
  }
