import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DistintaOrphansNotice } from "../DistintaSdPicker";

describe("DistintaOrphansNotice", () => {
  it("non mostra nulla senza CI orfani", () => {
    const { container } = render(<DistintaOrphansNotice orphans={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("elenca i CI presenti in CTRL ma non in Distinta, senza rimuoverli", () => {
    render(
      <DistintaOrphansNotice
        orphans={[
          { id: "1", code: "DIST-7", name: "Core Banking", from_distinta: true },
          { id: "2", code: "APM-9", name: "Anagrafica Clienti", from_distinta: false },
        ]}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "2 CI in CTRL non presenti nel Solution Design di Distinta",
    );
    expect(screen.getByText("DIST-7")).toBeInTheDocument();
    expect(screen.getByText(/Anagrafica Clienti/)).toHaveTextContent("(censito a mano)");
    expect(screen.getByText(/Non sono stati rimossi/)).toBeInTheDocument();
  });
});
