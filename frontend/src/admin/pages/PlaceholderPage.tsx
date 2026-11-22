import { adminStrings } from '../strings';
import { useAdminHead } from '../useAdminHead';

interface PlaceholderPageProps {
  title: string;
}

export default function PlaceholderPage({ title }: PlaceholderPageProps) {
  useAdminHead(`${title} | ConnectHub Admin`);
  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{adminStrings.adminBreadcrumb}</p>
      <h1 className="mt-2 text-3xl font-bold text-navy">{title}</h1>
      <section className="card-surface mt-6 p-8">
        <p className="main-copy text-body">{adminStrings.nextStep}</p>
      </section>
    </div>
  );
}
