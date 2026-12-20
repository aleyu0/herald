import type { Metadata } from "next";
import LegalPage, { ContactLink, LegalSection } from "@/components/LegalPage";

export const metadata: Metadata = {
  title: "Terms | Herald",
  description: "The terms for using Herald.",
};

export default function TermsPage() {
  return (
    <LegalPage title="Terms" lastUpdated="December 19, 2026">
      <LegalSection title="What Herald is">
        <p>
          Herald is a free student project from UC San Diego (CSE 190). It is provided as is, with
          no guarantee that it will stay online or that anything saved here will be kept.
        </p>
      </LegalSection>

      <LegalSection title="What you post">
        <p>
          Only upload flyers you&apos;re allowed to share. Don&apos;t post illegal, harmful or spam
          content. I can remove content or accounts.
        </p>
      </LegalSection>

      <LegalSection title="Check the details">
        <p>
          Event details are extracted from flyers by AI and can be wrong. Check the original flyer
          before you rely on them.
        </p>
      </LegalSection>

      <LegalSection title="Contact">
        <p>
          Questions? Email <ContactLink />.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
