import { Composition } from "remotion";
import { FinalDemo, type Data } from "./FinalDemo";
import scenes from "./scenes.json";

const data = scenes as unknown as Data;
const total = data.scenes.reduce((n, s) => n + Math.round(s.seconds * data.fps), 0);

export const Root = () => (
  <Composition id="FinalDemo" component={FinalDemo} durationInFrames={total} fps={data.fps} width={data.width}
    height={data.height} defaultProps={{ data }} />
);
