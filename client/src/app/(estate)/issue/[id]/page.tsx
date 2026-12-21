import IssueDetails from "@/components/issue/IssueDetails";
import type { Metadata } from "next";

export const metadata: Metadata = {
	title: "ApartmentOS | Деталі заявки",
	description:
		"Авторизовані користувачі можуть переглядати деталі своїх заявок та видаляти їх",
};

interface ParamsProps {
	params: Promise<{
		id: string;
	}>;
}

export default async function IssueDetailPage({ params }: ParamsProps) {
	return (
		<div>
			<IssueDetails params={await params} />
		</div>
	);
}
