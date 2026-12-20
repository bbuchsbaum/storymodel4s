package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.file.{Files, Path}
import storymodel4s.align.{ContextTag, DetailReference}
import storymodel4s.align.bridge.{TimedSegment, TimedSourceView}
import storymodel4s.core.{CastId, Checksum}
import storymodel4s.document.{CastMember, RowTag}
import storymodel4s.pipeline.SourceCastCli

/** The recall-blind packet joins the study edition and DL2 by every row, cell and clock. Cast
  * numbers are a prompt shorthand for the packet's own ordered dictionary.
  */
private[agentmapping] final class DetailSourcePacket private (
    val source: DetailReference.Source,
    val members: Vector[CastMember],
    val json: Json
):
  val id: String = Checksum.ofText(json.noSpaces).hex
  private val numbers = members.zipWithIndex.map((m, i) => m.id -> (i + 1)).toMap
  private val rows = source.view.segments.iterator.map(s => s.ordinal -> s).toMap

  /** Only verified, eligible rows can appear in a prompt. Unavailable rows remain in the packet. */
  val available: Vector[Int] =
    source.ordinals.filter(n => source.eligible(n) && source.evidence(n).isDefined)
  private val byScene = available.groupBy(n => rows(n).group.map(_.ordinal))
  def candidates(scene: Option[Int]): Vector[Int] = scene match
    case Some(_) => byScene.getOrElse(scene, Vector.empty)
    case None    => if available.size <= 120 then available else Vector.empty

  def show(selected: Vector[Int]): Json =
    val needed = selected
      .flatMap(n => source.evidence(n).toVector.flatMap(e => e.participants ++ e.speakers))
      .toSet
    def tags(ids: Set[CastId]) = Json.fromValues(ids.toVector.map(numbers).sorted.map(Json.fromInt))
    Json.obj(
      "cast" -> Json.fromValues(members.filter(m => needed(m.id)).map { m =>
        Json.obj(
          "id" -> Json.fromInt(numbers(m.id)),
          "label" -> Json.fromString(m.kind.written),
          "kind" -> Json.fromString(m.kind.token)
        )
      }),
      "rows" -> Json.fromValues(selected.map { n =>
        val e = source.evidence(n).get
        Json.obj(
          "row" -> Json.fromInt(n),
          "context" -> Json.fromString(e.context.toString),
          "participants" -> tags(e.participants),
          "speakers" -> tags(e.speakers),
          "action" -> Json.fromString(rows(n).text)
        )
      })
    )

private[agentmapping] object DetailSourcePacket:
  private def tags(ts: Vector[RowTag]): Set[CastId] =
    ts.collect { case RowTag.Member(id, _, _) => id }.toSet

  private def sameTime(
      view: TimedSourceView,
      segment: TimedSegment,
      t: SourceCastCli.Timed
  ): Boolean =
    segment.locus.exists { l =>
      view.parts(l.part).primaryAxis.timebase.exists { base =>
        val rate = base.scale
        def exact(tick: Long, seconds: BigDecimal) =
          val a = java.math.BigDecimal
            .valueOf(tick)
            .multiply(java.math.BigDecimal.valueOf(rate.numerator))
          val b = seconds.bigDecimal.multiply(java.math.BigDecimal.valueOf(rate.denominator))
          a.compareTo(b) == 0
        exact(l.startTick, t.start) && exact(l.endTick, t.end)
      }
    }

  /** Recover the cast from the pinned inputs, never from a caller's assertion or a cache of tags.
    */
  def read(
      view: TimedSourceView,
      path: Path,
      collection: Option[Int]
  ): Either[String, DetailSourcePacket] =
    val selected = view.segments.filter(_.collection.map(_.ordinal) == collection)
    for
      manifest <- SourceCastCli.inputs(Files.readString(path), path.toAbsolutePath.getParent)
      annotation <- manifest.input("annotation")
      labels <- manifest.input("labels")
      built <- SourceCastCli.build(annotation, labels, manifest.partStarts)
      (record, cast, timed, cells) = built
      _ <- Either.cond(
        selected.size == cells.size && selected
          .zip(cells)
          .forall((s, c) => s.text == c(SourceCastCli.ActionColumn).trim),
        (),
        "DL2 row count or action differs from source"
      )
      byRow = timed.map(t => t.record.row -> t).toMap
      paired = selected.zipWithIndex.flatMap((s, i) => byRow.get(i + 1).map(s -> _))
      _ <- Either.cond(
        paired.forall((s, t) => sameTime(view, s, t)),
        (),
        "DL2 row time differs from source"
      )
      clocks = paired.flatMap((s, t) => s.locus.map(l => t.part -> l.part)).distinct
      _ <- Either.cond(
        clocks.map(_._1).distinct.size == clocks.size &&
          clocks.map(_._2).distinct.size == clocks.size,
        (),
        "DL2 part clock differs from source"
      )
      evidence = selected.zipWithIndex.map { (s, i) =>
        // These rows describe observed actions, including the act of speaking. No independent
        // proposition inside reported speech, belief or intention is promoted to a world fact.
        s.ordinal -> byRow
          .get(i + 1)
          .map(t =>
            DetailReference.Evidence(
              ContextTag.NarratedWorld,
              tags(t.record.participants),
              tags(t.record.speakers)
            )
          )
      }
      source <- DetailReference.Source.of(view, annotation.sha256, collection, evidence)
      _ <- Either.cond(
        paired.forall((s, t) => source.rowId(s.ordinal).contains(t.record.id)),
        (),
        "DL2 row identity mismatch"
      )
      doc = Json.obj(
        "schema" -> Json.fromString("annotation-packet/v1"),
        "access" -> Json.fromString("local-pinned-annotation-only"),
        "actionComparison" -> Json.fromString("trim-ascii-control-and-space/v1"),
        "context" -> Json.fromString(ContextTag.NarratedWorld.toString),
        "artifact" -> Json.fromString(view.artifact.hex),
        "representation" -> Json.fromString(view.representation.digest.hex),
        "collection" -> collection.fold(Json.Null)(Json.fromInt),
        "rows" -> Json.fromValues(
          source.ordinals.map(n =>
            Json.obj(
              "row" -> Json.fromInt(n),
              "id" -> Json.fromString(source.rowId(n).get.value),
              "eligible" -> Json.fromBoolean(source.eligible(n)),
              "available" -> Json.fromBoolean(source.evidence(n).isDefined)
            )
          )
        ),
        "record" -> record
      )
    yield new DetailSourcePacket(source, cast.members, doc)
