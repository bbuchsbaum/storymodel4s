package storymodel4s.provider.agent

import cats.Id
import storymodel4s.amr.schema.StarterLexicon
import storymodel4s.core.{StorySource, SurfaceAnalyzer}
import storymodel4s.provider.parser.*

/** Emits and admits one corpus-free parser request/result replay witness.
  *
  * Copy beside the provider-agent tests in a standalone clone. The producer makes no provider call:
  * it derives an atlas from the existing parser test fixture, serializes the real request/v1
  * boundary, serializes a result/v2 from a local authored PENMAN reply, and replays both through
  * the real parser admission court.
  */
object ParserReplayJvmEvidence:

  private def right[A](value: Either[?, A]): A =
    value.fold(error => throw new AssertionError(error.toString), identity)

  private def bytes(root: java.nio.file.Path, name: String): String =
    java.nio.file.Files.readString(root.resolve(name))

  private def parse(
      request: String,
      result: String,
      runtime: RemoteRuntime,
      config: ParserConfig,
      batch: ParserBatch
  ): ParserBatchResult =
    val transport = new ParserTransport[Id]:
      def exchange(requestJson: String, timeoutMillis: Long): Either[TransportFailure, String] =
        if requestJson == request && timeoutMillis == config.timeoutMillis then Right(result)
        else
          Left(
            TransportFailure.Io(ProviderFailureCode.from("fixture-request-mismatch").toOption.get)
          )
    JsonAmrCandidateProvider[Id](
      ParserRuntime.Remote(runtime),
      config,
      StarterLexicon.lexicon,
      transport
    )
      .parse(batch)

  def main(args: Array[String]): Unit =
    val fixtureRoot = java.nio.file.Path.of(
      args.headOption.getOrElse("port/evidence/parser-replay")
    )
    // The source and PENMAN below are the first existing, admitted parser TestFixtures case.
    val source = right(StorySource.fromText("The boy wants to go. A girl sleeps."))
    val atlas = SurfaceAnalyzer.analyze(source)
    val inputs = atlas.sentences.zipWithIndex.map { (sentence, index) =>
      ParserSentenceInput
        .fromAtlas(
          right(ParserRequestId.from(s"request-$index")),
          atlas,
          sentence.id
        )
        .fold(error => throw new AssertionError(error.toString), identity)
    }
    val batch = right(ParserBatch.validated(inputs))
    val runtime = AgentFixtures.runtime
    val config = AgentFixtures.config
    val want = RequestItem.fromInput(batch.inputs(0))
    val sleep = RequestItem.fromInput(batch.inputs(1))
    val wantPenman = "(w / want-01~e.2 :ARG0 (b / boy~e.1) :ARG1 (g / go-02~e.4 :ARG0 b))"
    val sleepPenman = "(s / sleep-01~e.2 :ARG0 (g / girl~e.1))"
    def authored(item: RequestItem, penman: String): ItemResponse =
      val reply = ModelReply(runtime.model, penman, ModelStopReason.EndTurn, ReplyEvidence.Authored)
      ItemResponse(item, ReplyInterpretation.interpret(reply))
    val response = AgentEnvelope.encodeResponse(
      runtime.fingerprint.value,
      config.checksum.hex,
      // Deliberately reverse the two known request IDs: the court must restore request order.
      Vector(authored(sleep, sleepPenman), authored(want, wantPenman)),
      durationMillis = 0L
    )
    val request = ParserEnvelope.encodeRequest(batch, runtime, config)

    if request != bytes(fixtureRoot, "request.json") then
      throw new AssertionError("request fixture bytes drifted")
    if response != bytes(fixtureRoot, "result.json") then
      throw new AssertionError("result fixture bytes drifted")

    val admitted = parse(request, response, runtime, config, batch)
    if admitted.covered != 2 || admitted.misses.nonEmpty then
      throw new AssertionError(s"expected two admitted results, got ${admitted.misses}")
    if admitted.attempts.map(_.id) != batch.ids then
      throw new AssertionError("court did not restore request order by parser request id")
    if admitted.attempts.map(_.result.toOption.get.evidence.chart.concepts.size) != Vector(3, 2)
    then
      throw new AssertionError(
        "unexpected observed concept summary for the admitted fixture charts"
      )
    if admitted.attempts.map(_.result.toOption.get.evidence.chart.relations.size) != Vector(3, 1)
    then
      throw new AssertionError(
        "unexpected observed relation summary for the admitted fixture charts"
      )
    if !admitted.attempts.forall(_.receipt.decisions.exists {
        case ParserAttemptDecision.AlignmentSidecarAccepted(_) => true
        case _                                                 => false
      })
    then throw new AssertionError("admitted result lacked an accepted alignment sidecar")

    val inadmissible = response.replace("\"providerNodeId\":\"w\"", "\"providerNodeId\":\"\"")
    val refused = parse(request, inadmissible, runtime, config, batch)
    if refused.covered != 1 || refused.misses.size != 1 then
      throw new AssertionError(
        s"expected one admitted and one refused result, got ${refused.misses}"
      )
    if !refused.attempts
        .find(_.id.value == want.id)
        .exists(_.receipt.decisions.exists {
          case ParserAttemptDecision.ResultRejected(
                ParserFailure
                  .AlignmentSidecarInvalid(AlignmentSidecarIssue.ProviderNodeIdInvalid(0))
              ) =>
            true
          case _ => false
        })
    then throw new AssertionError("empty provider node id was not refused at row zero")

    println(request)
    println(response)
    println("PARSER_REPLAY_ADMISSION=success=2,reordered=2,inadmissible=provider-node-id:0")
