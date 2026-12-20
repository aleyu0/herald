import type { Metadata } from "next";
import LegalPage, { ContactLink, LegalSection } from "@/components/LegalPage";

export const metadata: Metadata = {
  title: "Privacy | Herald",
  description: "What Herald collects, how it is used, and who can see it.",
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy" lastUpdated="December 19, 2026">
      <p className="text-sm">Herald is a student project from UC San Diego (CSE 190).</p>

      <LegalSection title="What we collect">
        <ul className="list-disc pl-5 flex flex-col gap-2">
          <li>
            Your account: your name and email from Google sign-in, or your email and password if
            you sign up that way. Sign-in is handled by Supabase Auth.
          </li>
          <li>
            Flyer images you upload. If you scan a flyer but don&apos;t save the event, the image is
            deleted automatically after about a day.
          </li>
          <li>Event details you save, whether they came from a flyer or you typed them in.</li>
          <li>Edits you make to the extracted fields before saving a public event.</li>
          <li>Events you star, and organizers and tags you follow.</li>
          <li>A record of each successful scan, used to apply the monthly scan limit.</li>
        </ul>
        <p>
          Public events are also imported from the UC San Diego campus calendar and marked
          &ldquo;Official&rdquo;. Their images load directly from the calendar&apos;s image host, so
          that host receives your IP address when you open one of these events.
        </p>
      </LegalSection>

      <LegalSection title="How it's used">
        <p>
          Flyer images are sent to an AI model (Anthropic&apos;s Claude, through Cloudflare AI
          Gateway) to extract the event details. Event text may also be sent to it to suggest tags
          and check for duplicates.
        </p>
        <p>
          When you save a public event, your edits to the extracted fields are used to improve
          future extraction. They are sent to the same AI model and summarized, together with other
          users&apos; edits, into general guidance used for everyone&apos;s scans. Edits to private
          events are not used for this.
        </p>
      </LegalSection>

      <LegalSection title="Where it's stored">
        <p>
          The database, accounts and images are on Supabase. The backend runs on Render and the
          website runs on Vercel.
        </p>
      </LegalSection>

      <LegalSection title="Who sees what">
        <p>
          Public events, including their flyer images, are visible to everyone, even without an
          account. The event page doesn&apos;t show who posted them, but the data behind it includes
          the poster&apos;s internal account ID (not their name or email).
        </p>
        <p>
          Private events are visible only to you. Their flyer images are kept in private storage
          and shown to you through links that expire after an hour. I run Herald, so I can access
          stored data when I need to maintain it.
        </p>
      </LegalSection>

      <LegalSection title="Ads and tracking">
        <p>
          We don&apos;t sell your data or share it for ads, and Herald has no analytics or ad
          trackers. It uses cookies to keep you signed in and your browser&apos;s storage to remember
          your tag filters. The services named above may keep their own logs to run.
        </p>
      </LegalSection>

      <LegalSection title="Deleting your data">
        <p>
          Email <ContactLink /> to have your data deleted.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
