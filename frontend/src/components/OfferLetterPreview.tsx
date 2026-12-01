interface OfferLetterPreviewProps {
  companyName: string;
  candidateName?: string;
  designation: string;
  workLocation: string;
  joiningDate: string;
  probationMonths: number;
  validityDays: number;
  annualCtcInr: number;
  ctcBreakup: Record<string, number>;
  termsAndConditions: string;
}

const inrFormatter = new Intl.NumberFormat("en-IN");

export function OfferLetterPreview({
  companyName,
  candidateName,
  designation,
  workLocation,
  joiningDate,
  probationMonths,
  validityDays,
  annualCtcInr,
  ctcBreakup,
  termsAndConditions,
}: OfferLetterPreviewProps) {
  return (
    <div className="rounded-lg border border-primary-border bg-white p-4 text-xs text-ink shadow-sm space-y-3">
      <div className="border-b-2 border-primary pb-2">
        <h4 className="text-sm font-bold text-primary-deep">{companyName}</h4>
        <p className="text-[11px] text-ink-muted">Formal Employment Offer Letter</p>
      </div>

      <p className="leading-relaxed text-ink">
        {candidateName ? `Dear ${candidateName}, ` : ""}
        We are delighted to extend this formal employment offer for{" "}
        <strong>{designation}</strong> at <strong>{workLocation}</strong>, joining on{" "}
        <strong>{joiningDate}</strong> with annual compensation of{" "}
        <strong>INR {inrFormatter.format(annualCtcInr)}</strong> (probation {probationMonths}{" "}
        months, valid for {validityDays} days).
      </p>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="bg-primary-pale text-primary-deep">
              <th className="border border-primary-border px-2.5 py-1.5 font-semibold">
                Compensation Component
              </th>
              <th className="border border-primary-border px-2.5 py-1.5 text-right font-semibold">
                Annual Amount
              </th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(ctcBreakup || {}).map(([key, amount]) => (
              <tr key={key}>
                <td className="border border-border px-2.5 py-1 capitalize text-ink-secondary">
                  {key.replace(/_inr$/, "").replace(/_/g, " ")}
                </td>
                <td className="border border-border px-2.5 py-1 text-right font-medium text-ink">
                  INR {inrFormatter.format(amount)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rounded-md border border-border bg-canvas p-2.5">
        <p className="font-semibold text-primary-deep">Terms &amp; Conditions</p>
        <p className="mt-1 whitespace-pre-line text-ink-secondary">{termsAndConditions}</p>
      </div>
    </div>
  );
}
