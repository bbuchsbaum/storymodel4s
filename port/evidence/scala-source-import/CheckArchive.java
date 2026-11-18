import java.nio.file.Files;
import java.nio.file.Path;
import storymodel4s.codec.StoryModelCodec$;
import storymodel4s.story.StoryValidator$;

class CheckArchive {
    public static void main(String[] args) throws Exception {
        var codec = StoryModelCodec$.MODULE$;
        var read = codec.decode(Files.readString(Path.of(args[0])));
        if (read.isLeft()) throw new IllegalArgumentException(read.toString());
        var draft = read.toOption().get();
        var derive = storymodel4s.story.DiscourseTrajectory$.MODULE$;
        var trajectory = derive.derive(draft.graph(), draft.hierarchy(), draft.atlas(), draft.schemaVersion(), derive.derive$default$5()).toOption().get();
        var regenerated = storymodel4s.story.StoryModel$.MODULE$.draftText(draft.atlas(), draft.graph(), draft.hierarchy(), trajectory,
                draft.featureSpaces(), draft.sidecars(), draft.featureRefs(), draft.descriptors(), draft.hypotheses(), draft.sensoryProfiles(),
                draft.receipt(), draft.schemaVersion()).toOption().get();
        var checked = StoryValidator$.MODULE$.validate(regenerated);
        if (checked.validated().isEmpty()) throw new IllegalArgumentException(checked.report().toString());
        var model = checked.validated().get();
        Files.writeString(Path.of(args[1]), codec.encode(model) + "\n");
        System.out.println("Validated " + model.schemaVersion() + " with " + model.graph().situations().size() +
                " situations, " + model.graph().segments().size() + " segments, " + model.graph().contexts().size() + " contexts");
    }
}
