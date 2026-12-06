import { Link } from "react-router";

import { Page } from "../components/Page";

/** Never repeats the address: it could hold anything a visitor typed. */
export function NotFoundPage() {
  return (
    <Page title="Page not found">
      <p>There is no page at this address.</p>
      <p>
        <Link to="/home">Go to Home</Link>
      </p>
    </Page>
  );
}
