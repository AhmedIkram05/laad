import { useNavigate } from "react-router-dom";
import { ChevronLeft } from "lucide-react";

function BackButton() {
  const navigate = useNavigate();

  const handleBack = () => {
    // Deep links/bookmarks may have no in-app previous entry; going back
    // would leave the SPA (FE-41).
    const idx = window.history.state?.idx;
    if (typeof idx === "number") {
      if (idx > 0) navigate(-1);
      else navigate("/dashboard", { replace: true });
    } else if (window.history.length > 1) {
      navigate(-1);
    } else {
      navigate("/dashboard", { replace: true });
    }
  };

  return(
    <button
      onClick={handleBack}
      className="flex items-center gap-1 px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground hover:bg-secondary rounded-md transition-colors"
    >
      <ChevronLeft className="w-4 h-4" />
      <span>Back</span>
    </button>
  )
}

export default BackButton;
