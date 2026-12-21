import PostDetails from "@/components/post/PostDetails";
import type { Metadata } from "next";

export const metadata: Metadata = {
	title: "ApartmentOS | Деталі публікації",
	description: "Авторизовані користувачі можуть переглядати деталі публікацій",
};

interface ParamsProps {
	params: Promise<{
		slug: string;
	}>;
}

export default async function PostDetailPage({ params }: ParamsProps) {
	return (
		<>
			<PostDetails params={await params} />
		</>
	);
}
