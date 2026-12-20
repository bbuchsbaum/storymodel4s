package storymodel4s.pipeline.agentmapping

import io.circe.Json
import storymodel4s.align.{DetailCoverage, DetailReference}
import storymodel4s.core.*
import storymodel4s.features.*
import storymodel4s.recall.{DetailBucket, DetailCountingPolicy, DetailCounts}

/** Serialize three projections alongside the immutable account. The procedure and complete input
  * digest travel with the projections. Nothing here becomes a primitive claim of the account.
  */
private[agentmapping] object DetailReadout:
  import StudyExecution.required
  private val Policy = "supported-definite-row/v1"
  private val Protocol = "detail-readout/v1"
  private def str(s: String) = Json.fromString(s)
  private def num(i: Int) = Json.fromInt(i)
  private def arr(v: Vector[Json]) = Json.fromValues(v)
  private def key(t: FeatureTarget) = arr(FeatureTargetKey.parts(t).map(str))
  private def part(j: Json, k: String): Json = required(j.hcursor.get[Json](k))
  private def list(j: Json, k: String): Vector[Json] = required(j.hcursor.get[Vector[Json]](k))
  private def pick(j: Json, names: String*): Json = Json.fromFields(names.map(k => k -> part(j, k)))
  private def histogram(items: Vector[String]) =
    Json.fromFields(
      items.groupMapReduce(identity)(_ => 1)(_ + _).toVector.sortBy(_._1).map((k, v) => k -> num(v))
    )

  /** Only the native observations enter a raw feature track. Counts and coverage are derived below,
    * at the unit, atom and row grains at which they mean something.
    */
  private def track(
      id: String,
      vocab: Vector[String],
      data: Vector[(FeatureTarget, String, Option[SpanSet])],
      digest: Checksum
  ) =
    val space = FeatureSpace[String](
      FeatureSpaceId.unsafe(id),
      id,
      FeatureValueSchema.Categorical(vocab),
      None,
      Fingerprint.unsafe(Protocol.replace('/', ':')),
      normalized = false
    )
    val observations = data.map { (t, v, s) =>
      FeatureObservation(t, Estimate.observed(v), s, None)
    }
    val provenance = TrackProvenance(Provenance.deterministic(Protocol, digest), None)
    required(FeatureTrack.validated(FeatureTrack.raw(space, observations, provenance)))

  private[agentmapping] def state(s: DetailBundle.State): String = s match
    case DetailBundle.State.Answered(_)   => "answered"
    case DetailBundle.State.Partial(_, _) => "partial"
    case DetailBundle.State.Omitted       => "omitted"
    case DetailBundle.State.Unparsable(_) => "unparsable"

  private def status(s: DetailCoverage.State): String =
    import DetailCoverage.State.*
    s match
      case Present       => "present"
      case NotAssessable => "not-assessable"
      case Uncertain     => "uncertain"
      case NotEvidenced  => "not-evidenced-as-recalled"
      case Excluded      => "excluded"

  private def bucket(b: DetailBucket) = b.toString.toLowerCase(java.util.Locale.ROOT)

  private def recall(block: DetailBundle.Block, account: Json, digest: Checksum): Json =
    val units = block.units
    val inventory = block.admitted
    val kinds = DetailTokens.Kinds.map(_.swap)
    val unitStates = track(
      "dl1:unit-state",
      Vector("answered", "partial", "omitted", "unparsable"),
      units.map(u => (FeatureTarget.RecallUnit(u.unit), state(u.state), Some(SpanSet.one(u.span)))),
      digest
    )
    val contents = track(
      "dl1:kind",
      DetailTokens.Kinds.keys.toVector.sorted,
      inventory.atoms.map(a => (FeatureTarget.DetailAtom(a.id), kinds(a.kind), Some(a.support))),
      digest
    )
    val counts = DetailCountingPolicy.values.toVector.map { policy =>
      required(DetailCounts.of(inventory, block.target, policy))
    }
    val labels =
      counts.map(c => c.policy.version -> c.contributions.map((a, b) => a.id -> bucket(b)).toMap)
    val unitWires = list(part(part(account, "study"), "detail"), "units")
    val table = units.zip(unitWires).map { (u, wire) =>
      val target = FeatureTarget.RecallUnit(u.unit)
      val atoms = u.atoms.zip(listIfPresent(wire, "atoms")).map { (atom, j) =>
        val t = FeatureTarget.DetailAtom(atom.id)
        Json.obj(
          "target" -> key(t),
          "start" -> num(atom.support.minSpan.start),
          "endExclusive" -> num(atom.support.minSpan.endExclusive),
          "kind" -> str(contents.byTarget(t).estimate.toOption.get),
          "address" -> part(j, "address"),
          "discourse" -> part(j, "discourse"),
          "buckets" -> Json.fromFields(labels.map((name, m) => name -> str(m(atom.id))))
        )
      }
      Json.obj(
        "u" -> num(u.u),
        "target" -> key(target),
        "state" -> str(unitStates.byTarget(target).estimate.toOption.get),
        "span" -> part(wire, "span"),
        "coveredCodeUnits" -> u.covered.fold(Json.Null)(num),
        "admitted" -> u.covered.fold(Json.Null)(_ => num(u.atoms.size)),
        "refusals" -> u.covered.fold(Json.Null)(_ => part(wire, "refused")),
        "reason" -> wire.hcursor.downField("reason").focus.getOrElse(Json.Null),
        "atoms" -> arr(atoms)
      )
    }
    val totals = counts.map { c =>
      c.policy.version -> Json.obj(
        "counts" -> Json.fromFields(
          DetailBucket.values.toVector.map(b => bucket(b) -> num(c.count(b)))
        ),
        "denominator" -> num(c.denominator),
        "fractionInternal" -> c.fractionInternal.fold(Json.Null)(Json.fromDoubleOrNull)
      )
    }
    Json.obj(
      "aggregation" -> str("one-per-admitted-atom/v1"),
      "unitStates" -> histogram(units.map(u => state(u.state))),
      "policies" -> Json.fromFields(totals),
      "units" -> arr(table)
    )

  private def listIfPresent(j: Json, k: String): Vector[Json] =
    required(j.hcursor.get[Option[Vector[Json]]](k)).getOrElse(Vector.empty)

  private def correspondence(account: Json): Vector[Json] =
    list(account, "bindings").zipWithIndex.flatMap { (b, i) =>
      val ms = list(b, "members")
      ms.zipWithIndex.map { (m, j) =>
        val base = Json.obj(
          "atom" -> part(b, "atom"),
          "binding" -> num(i),
          "member" -> num(j),
          "alternative" -> Json.fromBoolean(ms.size > 1),
          "referenceStatus" -> part(b, "referenceStatus")
        )
        base.deepMerge(pick(m, "kind", "rows", "context", "actor", "status", "grade", "severity"))
      }
    }

  private def coverage(c: DetailCoverage, links: Vector[Json], digest: Checksum): Json =
    val evidence = track(
      "dl2:availability",
      Vector("available", "unavailable"),
      c.source.ordinals.map { n =>
        (
          FeatureTarget.SourceRow(c.source.rowId(n).get),
          if c.source.evidence(n).isDefined then "available" else "unavailable",
          None
        )
      },
      digest
    )
    val rows = c.rows.map { (n, s) =>
      val t = FeatureTarget.SourceRow(c.source.rowId(n).get)
      val citations = c
        .citations(n)
        .map((r, j) => (r.atom.id.value, j))
        .sorted
        .map((id, j) => Json.obj("atom" -> str(id), "member" -> num(j)))
      Json.obj(
        "row" -> num(n),
        "target" -> key(t),
        "eligible" -> Json.fromBoolean(c.source.eligible(n)),
        "available" -> Json.fromBoolean(
          evidence.byTarget(t).estimate.toOption.contains("available")
        ),
        "state" -> str(status(s)),
        "citations" -> arr(citations)
      )
    }
    Json.obj(
      "policy" -> str(Policy),
      "eligible" -> num(c.eligible),
      "assessable" -> num(c.assessable),
      "states" -> histogram(c.rows.map((_, s) => status(s))),
      "referenceStatus" -> histogram(
        links
          .filter(j => part(j, "member") == num(0))
          .map(j => required(j.hcursor.get[String]("referenceStatus")))
      ),
      "assessmentStatus" -> histogram(links.map(j => required(j.hcursor.get[String]("status")))),
      "rows" -> arr(rows)
    )

  def bundle(
      account: Json,
      block: DetailBundle.Block,
      source: DetailReference.Source,
      references: Vector[DetailReference]
  ): Json =
    val digest = Checksum.ofText(account.noSpaces + "\n")
    val c = required(DetailCoverage.of(source, block.admitted, references))
    val links = correspondence(account)
    val views = Json.obj(
      "schema" -> str(Protocol),
      "accountSha256" -> str(digest.hex),
      "identity" -> pick(part(part(account, "study"), "provenance"), "participant", "session"),
      "source" -> part(account, "packetSha256"),
      "interpretation" -> str("referent"),
      "grain" -> str("annotation-row"),
      "selection" -> str("all-recorded/no-threshold"),
      "weights" -> Json.Null,
      "recall" -> recall(block, account, digest),
      "correspondence" -> arr(links),
      "coverage" -> coverage(c, links, digest)
    )
    Json.obj(
      "schema" -> str("storymodel4s.detail-bundle/v1"),
      "account" -> account,
      "views" -> views
    )
