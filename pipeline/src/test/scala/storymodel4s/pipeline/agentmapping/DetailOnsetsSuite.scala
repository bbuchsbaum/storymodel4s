package storymodel4s.pipeline.agentmapping

import io.circe.Json
import munit.FunSuite
import storymodel4s.align.OnsetLevelProjection.{Bins, Layer}
import storymodel4s.core.*

/** Match hand-counted word onsets, overlapping details and absent bins on a synthetic clock. */
class DetailOnsetsSuite extends FunSuite:
  private def ok[A](e: Either[?, A]): A = e.fold(e => fail(e.toString), identity)
  private val csv =
    "Words,i,j,k,onset\nx,0,0,0,0.0\ny,0,0,0,0.3\nz,0,0,0,1.5\nw,0,0,0,4.5\n"
      .getBytes(java.nio.charset.StandardCharsets.UTF_8)
  private val (graph, inventory) = ok(ReferenceParity.recall(csv))
  private val (clock, _) = ok(ReferenceParity.timing(csv, graph, inventory))
  private def t(i: Int) = ok(ExactRational.of(i * 3L, 2L))
  private val bins = ok(Bins.checked(clock.clock, Vector.tabulate(3)(i => (t(i), t(i + 1)))))
  private val projected = DetailOnsets.project(
    graph,
    clock,
    bins,
    Layer.Atom,
    Vector(
      (TextSpan.unsafe(0, 3), "a", "event"),
      (TextSpan.unsafe(0, 3), "b", "person"),
      (TextSpan.unsafe(2, 5), "c", "event"),
      (TextSpan.unsafe(6, 7), "d", "event"),
      (TextSpan.unsafe(1, 2), "e", "unknown")
    ),
    Checksum.ofBytes(csv)
  )
  private val results = ok(projected.hcursor.get[Vector[Json]]("bins"))

  test("even a well-formed foreign session cannot use the released clock"):
    val other = Json.obj(
      "provenance" -> Json.obj(
        "participant" -> Json.fromString("anon"),
        "session" -> Json.fromString("different"),
        "segmentation" -> Json.obj("artifactSha256" -> Json.fromString("0" * 64))
      )
    )
    val result = StudyExecution.guard(DetailOnsets.checkSession(other))
    assertEquals(result, Left("unverified recording and session"))

  test("count distinct supports in each bin while retaining same-span claims"):
    val first = results.head.hcursor
    assertEquals(ok(first.get[Vector[String]]("links")), Vector("a", "b", "c"))
    assertEquals(ok(first.get[Vector[String]]("labels")), Vector("event", "person"))
    assertEquals(ok(first.get[Int]("covered")), 2)
    assertEquals(ok(first.get[Int]("sampledSupports")), 2)
    assertEquals(ok(results(1).hcursor.get[Vector[String]]("links")), Vector("c"))

  test("half-open bins retain wordless and out-of-grid evidence, with no imputation"):
    assertEquals(ok(projected.hcursor.get[Int]("outside")), 1)
    assertEquals(ok(projected.hcursor.get[Vector[String]]("wordless")), Vector("e"))
    assertEquals(ok(projected.hcursor.get[Vector[String]]("unsampled")), Vector("d"))
    assertEquals(ok(results(2).hcursor.get[Json]("labels")), Json.Null)
    assertEquals(ok(results(2).hcursor.get[String]("absence")), "NoSample")
