(() => {
    const grid = document.getElementById("item-grid");
    const link = document.getElementById("load-more");
    const status = document.getElementById("load-more-status");
    if (!grid || !link) return;

    let loading = false;

    async function loadNextPage() {
        if (loading || !link.isConnected) return;
        loading = true;
        link.setAttribute("aria-disabled", "true");
        if (status) status.textContent = "Loading more items…";

        try {
            const url = new URL(link.href);
            url.searchParams.set("partial", "1");
            const response = await fetch(url, { headers: { "Accept": "application/json" } });
            if (!response.ok) throw new Error("Could not load the next page.");
            const data = await response.json();
            grid.insertAdjacentHTML("beforeend", data.html);

            if (data.next_page === null) {
                link.remove();
                if (status) status.remove();
                if (observer) observer.disconnect();
            } else {
                url.searchParams.set("page", data.next_page);
                url.searchParams.delete("partial");
                link.href = url.pathname + url.search;
                link.removeAttribute("aria-disabled");
                if (status) status.textContent = "Scroll to load more items";
            }
        } catch (error) {
            if (status) status.textContent = "Could not load items. Use the button to try again.";
            link.removeAttribute("aria-disabled");
        } finally {
            loading = false;
        }
    }

    link.addEventListener("click", (event) => {
        event.preventDefault();
        loadNextPage();
    });

    const observer = "IntersectionObserver" in window
        ? new IntersectionObserver((entries) => {
            if (entries.some((entry) => entry.isIntersecting)) loadNextPage();
        }, { rootMargin: "300px" })
        : null;
    if (observer) observer.observe(link);
})();
