// Nebula's logo at sidebar size: the spiral galaxy and its star, one colour, no tile. #111 on light, white on dark,
// following Nebula's Theme setting (System follows Windows). Drawn by assets/brand/nebula_logo.py.
import mark from "../assets/brand/nebula-mark.svg";
import markDark from "../assets/brand/nebula-mark-dark.svg";

export const Mark = ({ size = 22 }: { size?: number }) => (
  <span className="mark" style={{ width: size, height: size }} aria-hidden>
    <img className="on-light" src={mark} width={size} height={size} alt="" draggable={false} />
    <img className="on-dark" src={markDark} width={size} height={size} alt="" draggable={false} />
  </span>
);
