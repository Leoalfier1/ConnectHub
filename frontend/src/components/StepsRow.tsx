import { useI18n } from '../i18n/I18nProvider';

export default function StepsRow() {
  const { t } = useI18n();

  const steps = [
    { number: t('step1Number'), title: t('step1Title'), body: t('step1Body') },
    { number: t('step2Number'), title: t('step2Title'), body: t('step2Body') },
    { number: t('step3Number'), title: t('step3Title'), body: t('step3Body') },
  ];

  return (
    <section aria-label="Three steps" className="grid grid-cols-1 gap-8 md:grid-cols-3 md:gap-10">
      {steps.map((step) => (
        <div key={step.number}>
          <p className="text-sm font-semibold text-muted">{step.number}</p>
          <h2 className="mt-1 font-bold text-navy">{step.title}</h2>
          <p className="main-copy mt-2 text-muted">{step.body}</p>
        </div>
      ))}
    </section>
  );
}
