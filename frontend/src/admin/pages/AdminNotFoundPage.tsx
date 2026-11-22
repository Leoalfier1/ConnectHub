import { Link } from 'react-router-dom';
import { adminStrings } from '../strings';
import { useAdminHead } from '../useAdminHead';

export default function AdminNotFoundPage() {
  useAdminHead(adminStrings.adminNotFoundHead);
  return (
    <div>
      <h1 className="text-3xl font-bold text-navy">{adminStrings.adminNotFoundTitle}</h1>
      <section className="card-surface mt-6 p-8">
        <p className="main-copy text-body">{adminStrings.adminNotFoundBody}</p>
        <Link to="/admin" className="primary-button mt-6 inline-flex items-center px-5 font-semibold">
          {adminStrings.backToDashboard}
        </Link>
      </section>
    </div>
  );
}
