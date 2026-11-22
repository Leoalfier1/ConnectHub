import { Link } from 'react-router-dom';
import { adminStrings } from '../strings';

const S = adminStrings.wizard;
const ROUTES = ['source', 'extraction', 'metadata', 'indexing', 'submit'];

interface WizardStepperProps {
  current: number;
  draftId?: string;
  maxStep: number;
}

export default function WizardStepper({ current, draftId, maxStep }: WizardStepperProps) {
  return (
    <nav aria-label={S.heading} className="mt-6 border-b border-[#EDF1F7] pb-4">
      <ol className="flex flex-wrap gap-2">
        {S.steps.map((name, index) => {
          const step = index + 1;
          const active = step === current;
          const available = draftId ? step <= Math.max(1, maxStep) : step === 1;
          const className = `rounded-full px-4 py-2 text-xs font-bold ${
            active ? 'bg-navy text-white' : available ? 'bg-[#EAF1FB] text-navy' : 'bg-[#F1F5FA] text-slate-500'
          }`;
          const content = <span>{`${step}. ${name}`}</span>;
          return (
            <li key={name}>
              {available && draftId ? (
                <Link to={`/admin/upload/${draftId}/${ROUTES[index]}`} className={className} aria-current={active ? 'step' : undefined}>
                  {content}
                </Link>
              ) : (
                <span className={className} aria-current={active ? 'step' : undefined}>
                  {content}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
