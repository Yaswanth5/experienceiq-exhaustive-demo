/** Stands where a value will go. Screen readers hear words, not a dash. */
export function Placeholder() {
  return (
    <>
      <span aria-hidden="true">—</span>
      <span className="visually-hidden">Not available</span>
    </>
  );
}
