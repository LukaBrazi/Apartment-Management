import PostTagCard from "@/components/cards/PostTagCard";
import type { Metadata } from "next";

export const metadata: Metadata = {
	title: " ApartmentOS | Теги",
	description: "Авторизовані користувачі можуть переглядати публікації за тегом",
};

interface SlugParamsProps {
	params: Promise<{
		tagSlug: string;
	}>;
}

export default async function TagPostsPage({ params }: SlugParamsProps) {
	return (
		<>
			<PostTagCard params={await params} />
		</>
	);
}
