import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { CartsView } from "./components/CartsView";
import { EventsChannelView } from "./components/EventsChannelView";
import { NewLookModal } from "./components/NewLookModal";
import { OnboardingView } from "./components/OnboardingView";
import { SavedLooksView } from "./components/SavedLooksView";
import { SmsAlertsView } from "./components/SmsAlertsView";
import { TopNav } from "./components/TopNav";
import {
  ALERT_TRIGGERS,
  INITIAL_CART,
  INITIAL_EVENT,
  INITIAL_LOOKS,
  INITIAL_LOOK_META,
  INITIAL_ONBOARDING,
  INITIAL_SMS_LOGS,
  INITIAL_USER,
} from "./data/mockData";
import { getApiStatus, stylistApi } from "./lib/api";
import { maskPhone } from "./lib/security";
import type {
  AlertTrigger,
  Cart,
  EventContext,
  Job,
  Look,
  LookMeta,
  NavTab,
  OnboardingProfile,
  Product,
  Sizes,
  SmsDispatchLog,
  User,
} from "./types/api";

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>("saved-looks");
  const [user, setUser] = useState<User>(INITIAL_USER);
  const [onboarding, setOnboarding] = useState<OnboardingProfile>(INITIAL_ONBOARDING);
  const [eventContext, setEventContext] = useState<EventContext>(INITIAL_EVENT);
  const [looks, setLooks] = useState<Look[]>(INITIAL_LOOKS);
  const [lookMeta, setLookMeta] = useState<Record<string, LookMeta>>(INITIAL_LOOK_META);
  const [cart, setCart] = useState<Cart>(INITIAL_CART);
  const [smsLogs, setSmsLogs] = useState<SmsDispatchLog[]>(INITIAL_SMS_LOGS);
  const [newLookOpen, setNewLookOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const hydrate = async () => {
      try {
        const [meRes, looksRes, cartRes] = await Promise.all([
          stylistApi.getMe(),
          stylistApi.getLooks(),
          stylistApi.getCart(),
        ]);
        if (!active) return;
        setUser(meRes);
        setLooks(looksRes.looks);
        setCart(cartRes);
      } catch (err) {
        if (!active) return;
        setToastMessage(err instanceof Error ? err.message : "Failed to load session data.");
      }
    };
    void hydrate();
    return () => {
      active = false;
    };
  }, []);

  const cartCount = cart.groups.reduce((sum, g) => sum + g.items.length, 0);

  const handleVoteLook = (lookId: string) => {
    setLookMeta((prev) => {
      const current = prev[lookId];
      if (!current) return prev;
      return {
        ...prev,
        [lookId]: {
          ...current,
          votes: current.votes + 1,
        },
      };
    });
    setToastMessage("Tapback vote recorded for this look.");
  };

  const handleTallyPoll = () => {
    let topId = looks[0]?.id ?? "";
    let topVotes = -1;
    for (const look of looks) {
      const votes = lookMeta[look.id]?.votes ?? 0;
      if (votes > topVotes) {
        topVotes = votes;
        topId = look.id;
      }
    }

    setLookMeta((prev) => {
      const next: Record<string, LookMeta> = {};
      for (const [id, meta] of Object.entries(prev)) {
        next[id] = { ...meta, isWinner: id === topId };
      }
      return next;
    });

    const winningLook = looks.find((l) => l.id === topId);
    if (winningLook) {
      const totalVotes = looks.reduce((sum, l) => sum + (lookMeta[l.id]?.votes ?? 0), 0);
      setEventContext((prev) => ({
        ...prev,
        voteSummary: `${totalVotes} friend votes via Linq Group Chat`,
      }));
      const nowLabel = new Date().toLocaleTimeString("en-US", {
        hour: "numeric",
        minute: "2-digit",
      });
      setSmsLogs((prev) => [
        {
          id: `sms-${Date.now()}`,
          time: nowLabel,
          channelType: "Linq iMessage • Tally",
          recipientMasked: eventContext.groupName,
          messageBody: `★ ${winningLook.title} wins (${topVotes} votes)! Sent checkout links to group.`,
          status: "Delivered",
        },
        ...prev,
      ]);
      setToastMessage(`Group poll tallied: ${winningLook.title} leads with ${topVotes} votes.`);
    }
  };

  const handleSaveLookToCart = async (lookId: string) => {
    const updatedLook = await stylistApi.saveLook(lookId);
    const updatedCart = await stylistApi.getCart();
    setLooks((prev) => prev.map((l) => (l.id === lookId ? updatedLook : l)));
    setCart(updatedCart);
    setToastMessage(`Saved "${updatedLook.title}" and synced items to your cart.`);
  };

  const handleAddSingleItem = async (product: Product, lookId: string) => {
    const defaultSize =
      product.category === "accessory"
        ? "One Size"
        : product.category === "shoes"
          ? user.sizes.shoes
          : user.sizes.top;
    await stylistApi.addCartItem({
      product_id: product.id,
      size: defaultSize ?? null,
      look_id: lookId,
    });
    const updatedCart = await stylistApi.getCart();
    setCart(updatedCart);
    setToastMessage(`Added ${product.name} to your cart.`);
  };

  const handleChangeCartSize = async (cartItemId: string, size: string) => {
    const existingItem = cart.groups
      .flatMap((g) => g.items)
      .find((item) => item.id === cartItemId);
    if (!existingItem) return;
    try {
      const updatedCart = await stylistApi.updateCartItemSize(existingItem, size);
      setCart(updatedCart);
      setToastMessage(`Updated ${existingItem.product.name} to size ${size}.`);
    } catch (err) {
      setToastMessage(err instanceof Error ? err.message : "Could not update item size.");
    }
  };

  const handleRemoveCartItem = async (cartItemId: string) => {
    await stylistApi.removeCartItem(cartItemId);
    const updatedCart = await stylistApi.getCart();
    setCart(updatedCart);
    setToastMessage("Removed item from cart.");
  };

  const handleTriggerAlert = (trigger: AlertTrigger) => {
    const nowLabel = new Date().toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit",
    });
    setSmsLogs((prev) => [
      {
        id: `sms-${Date.now()}`,
        time: nowLabel,
        channelType:
          trigger.kind === "shipping" ? "Proactive • Shipping" : "Proactive • Weather",
        recipientMasked: maskPhone(onboarding.phoneE164),
        messageBody: trigger.body,
        status: "Delivered",
      },
      ...prev,
    ]);
    setToastMessage(`Dispatched ${trigger.badgeLabel} to ${maskPhone(onboarding.phoneE164)}.`);
  };

  const handleUpdateSizes = async (sizes: Partial<Sizes>) => {
    const updated = await stylistApi.updateMe({ sizes });
    setUser(updated);
  };

  const handleUploadPhoto = async (file: File) => {
    const updated = await stylistApi.uploadPhoto(file);
    setUser(updated);
    setToastMessage("Full-body photo updated for Virtual Try-On.");
  };

  const handleDeletePhoto = async () => {
    await stylistApi.deletePhoto();
    const updated = await stylistApi.getMe();
    setUser(updated);
    setToastMessage("Fitting room photo deleted permanently.");
  };

  const handleJobCompleted = (job: Job) => {
    setLooks(job.looks);
    setLookMeta((prev) => {
      const next = { ...prev };
      job.looks.forEach((look, idx) => {
        next[look.id] = {
          lookId: look.id,
          subtitle: look.title,
          storeSummary: Array.from(new Set(look.items.map((i) => i.store))).join(" + "),
          illustration:
            look.items.some((i) => /knit|turtleneck/i.test(i.name))
              ? "holiday-knit"
              : idx === 0
                ? "napa-terracotta"
                : "napa-olive",
          votes: idx === 0 ? 2 : 1,
          isWinner: idx === 0,
          paletteScore: 9.2,
          venueScore: 9.0,
          fitScore: 9.1,
          sceneCaption: "Styled from POST /api/style",
          pipelineSteps: {
            shopper: "OpenAI Shopper + Scene",
            tryon: user.has_photo ? "Google Virtual Try-On" : "Try-On Skipped",
            critic:
              look.critic.status === "ready"
                ? `Nebius Critic ${look.critic.score.toFixed(1)}/10`
                : "Nebius Critic",
          },
        };
      });
      return next;
    });
    setEventContext((prev) => ({
      ...prev,
      eyebrow: "NEW STYLING SESSION",
      title: job.request_text.slice(0, 48),
      scheduleLabel: "Generated via POST /api/style",
      voteSummary: "Ready for group poll or direct save",
      jobId: job.id,
    }));
    setActiveTab("saved-looks");
    setToastMessage("New styled looks loaded.");
  };

  const apiStatus = getApiStatus();

  return (
    <div className="app-shell">
      <TopNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        cartCount={cartCount}
        phoneE164={onboarding.phoneE164}
        phoneConnected={onboarding.phoneConnected}
        userName={onboarding.fullName}
        apiModeLabel={apiStatus.mode === "live" ? "Live API" : "Demo data (Mock)"}
        onOpenNewLook={() => setNewLookOpen(true)}
      />

      <main className="page-container">
        {apiStatus.mode === "mock" && (
          <div className="demo-banner" role="status">
            <span className="demo-banner-badge">Demo data</span>
            <span className="demo-banner-reason">{apiStatus.reason}</span>
          </div>
        )}

        {toastMessage && (
          <div className="banner-toast" role="status">
            <span>{toastMessage}</span>
            <button
              type="button"
              onClick={() => setToastMessage(null)}
              aria-label="Dismiss notification"
              style={{
                background: "transparent",
                border: "none",
                color: "#ffffff",
                cursor: "pointer",
                display: "inline-flex",
              }}
            >
              <X size={15} />
            </button>
          </div>
        )}

        {activeTab === "saved-looks" && (
          <SavedLooksView
            eventContext={eventContext}
            looks={looks}
            lookMeta={lookMeta}
            cart={cart}
            customPhotoUrl={user.photo_url}
            onSelectVote={handleVoteLook}
            onTallyPoll={handleTallyPoll}
            onSaveLookToCart={handleSaveLookToCart}
            onAddSingleItemToCart={handleAddSingleItem}
            onNavigateToCart={() => setActiveTab("carts")}
          />
        )}

        {activeTab === "carts" && (
          <CartsView
            cart={cart}
            onChangeItemSize={(id, size) => void handleChangeCartSize(id, size)}
            onRemoveItem={(id) => void handleRemoveCartItem(id)}
          />
        )}

        {activeTab === "events" && (
          <EventsChannelView
            eventContext={eventContext}
            looks={looks}
            lookMeta={lookMeta}
            logs={smsLogs}
            onVoteLook={handleVoteLook}
            onTallyPoll={handleTallyPoll}
            onOpenSavedLooks={() => setActiveTab("saved-looks")}
          />
        )}

        {activeTab === "sms-alerts" && (
          <SmsAlertsView
            triggers={ALERT_TRIGGERS}
            logs={smsLogs}
            onTriggerAlert={handleTriggerAlert}
          />
        )}

        {activeTab === "onboarding" && (
          <OnboardingView
            user={user}
            profile={onboarding}
            onUpdateProfile={(patch) => setOnboarding((prev) => ({ ...prev, ...patch }))}
            onUpdateSizes={handleUpdateSizes}
            onUploadPhoto={handleUploadPhoto}
            onDeletePhoto={handleDeletePhoto}
            onCompleteOnboarding={() => {
              setToastMessage("Dressing room profile saved.");
              setActiveTab("saved-looks");
            }}
          />
        )}
      </main>

      <NewLookModal
        open={newLookOpen}
        onClose={() => setNewLookOpen(false)}
        onJobCompleted={handleJobCompleted}
      />
    </div>
  );
};
