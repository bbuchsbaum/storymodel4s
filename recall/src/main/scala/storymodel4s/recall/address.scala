package storymodel4s.recall

import storymodel4s.core.{DetailId, EpisodeId}

/** How a detail relates to an episode (design record §63.1). */
enum EpisodeScope:
  case TargetSpecific, OtherSpecific, Extended, RepeatedOrCategoric

/** Kinds of personal knowledge a detail can be addressed to (design record §63.1). */
enum PersonalKnowledgeKind:
  case AutobiographicalFact, SelfKnowledge, RelationshipKnowledge, LifePeriodKnowledge,
    HabitOrRoutine

/** Discourse destinations of the Autobiographical Interview: not memory content at all.
  *
  * `Association` (thematic/associative comment, design record §6.1) and `Inference` (content the
  * participant derives rather than reports remembering) extend the §63.1 list so that every
  * recall-side [[storymodel4s.recall.DiscourseFunction]] has an explicit destination; nothing is
  * ever routed to an episode by default (see [[MemoryAddress.discourseOf]]).
  */
enum InterviewDiscourseFunction:
  case Metacognitive, Editorial, Evaluation, ConversationalRepair, TaskCommentary, Association,
    Inference
  case Repetition(of: DetailId)

/** Where a detail is addressed in memory. Traditional "internal/external" is a projection of this
  * vocabulary by a scoring policy, never a primitive.
  *
  * It lives in `recall`, not `interview`, by ADR 0030: `interview` sits above `recall` and `align`,
  * and both must be able to address detail atoms.
  */
enum MemoryAddress:
  case Episode(id: EpisodeId, scope: EpisodeScope)
  case PersonalKnowledge(kind: PersonalKnowledgeKind)
  case GeneralKnowledge
  case Discourse(function: InterviewDiscourseFunction)
  case Unresolved

  def isTargetSpecific: Boolean = this match
    case Episode(_, EpisodeScope.TargetSpecific) => true
    case _                                       => false

object MemoryAddress:
  /** Total mapping from a recall unit's discourse function to a non-episodic destination.
    *
    * `None` means the function carries episodic content whose episode must be induced
    * (`EpisodicAssertion`, `Summary`); every other function has an explicit non-episodic home.
    * `Uninterpretable` speech is `Unresolved`, not discourse and not an episode.
    */
  def discourseOf(f: DiscourseFunction): Option[MemoryAddress] = f match
    case DiscourseFunction.EpisodicAssertion => None
    case DiscourseFunction.Summary           => None
    case DiscourseFunction.Inference   => Some(Discourse(InterviewDiscourseFunction.Inference))
    case DiscourseFunction.Association =>
      Some(Discourse(InterviewDiscourseFunction.Association))
    case DiscourseFunction.Evaluation => Some(Discourse(InterviewDiscourseFunction.Evaluation))
    case DiscourseFunction.SourceMonitoring =>
      Some(Discourse(InterviewDiscourseFunction.Metacognitive))
    case DiscourseFunction.TaskCommentary =>
      Some(Discourse(InterviewDiscourseFunction.TaskCommentary))
    case DiscourseFunction.Uninterpretable => Some(Unresolved)
    // The interview pipeline classifies its own units. One that arrives unassessed has no
    // address it could be given, so it is unresolved, never an episode by default.
    case DiscourseFunction.NotAssessed => Some(Unresolved)
