import { AuthFormHeader } from "@/components/forms/auth";
import UpdatePostForm from "@/components/forms/update-post/UpdatePostForm";
import React from "react";

interface UpdateParamsProps {
	params: Promise<{
		slug: string;
	}>;
}

export default async function UpdatePostPage({ params }: UpdateParamsProps) {
	return (
		<div>
			<AuthFormHeader
				title="Редагувати публікацію"
				staticText="Хочете повернутись?"
				linkText="До публікацій"
				linkHref="/welcome"
			/>
			<div className="mt-7 sm:mx-auto sm:w-full sm:max-w-[480px]">
				<div className="bg-lightGrey dark:bg-deepBlueGrey rounded-xl px-6 py-12 shadow sm:rounded-lg sm:px-12 md:rounded-3xl">
					<UpdatePostForm params={await params} />
				</div>
			</div>
		</div>
	);
}
