import { useState } from "react";
import { Check, ChevronsUpDown } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { cn } from "@/lib/utils";

export function SearchableSelect({ value, onChange, options, placeholder = "Select…", testid }) {
  const [open, setOpen] = useState(false);
  const selected = options.find((o) => String(o.value) === String(value));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          data-testid={testid}
          className="flex items-center justify-between gap-2 rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] cursor-pointer min-w-[200px] hover:border-[#3a4a6a]"
        >
          <span className={cn("truncate", !selected && "text-slate-400")}>{selected ? selected.label : placeholder}</span>
          <ChevronsUpDown size={15} className="shrink-0 text-slate-400" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[280px] p-0 bg-[#0d1322] border-[#2c3850]" align="start">
        <Command className="bg-transparent">
          <CommandInput placeholder="Search…" className="text-slate-100" />
          <CommandList>
            <CommandEmpty>No match found.</CommandEmpty>
            <CommandGroup>
              {options.map((o) => (
                <CommandItem
                  key={o.value}
                  value={o.label}
                  onSelect={() => { onChange(String(o.value) === String(value) ? "" : o.value); setOpen(false); }}
                  className="text-slate-200 aria-selected:bg-white/10 cursor-pointer"
                  data-testid={`option-${o.value}`}
                >
                  <Check size={15} className={cn("mr-2", String(o.value) === String(value) ? "opacity-100 text-[#4f8dfd]" : "opacity-0")} />
                  <span className="truncate">{o.label}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
