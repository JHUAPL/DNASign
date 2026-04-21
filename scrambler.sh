#!/bin/bash

############################################
# 1. Helper function to display a progress bar
############################################
progress_bar() {
  local duration=$1  # Number of 'steps' or cycles to show

  echo -n "Progress: ["
  for ((i=0; i<$duration; i++)); do
    echo -n "#"
    sleep 0.1
  done
  echo "] Done!"
}

############################################
# 2. Shuffle function: only shuffle lines 
#    consisting exclusively of A, C, T, G
############################################
shuffle_lines_only_ACTG() {
  awk '
    BEGIN { srand() }
    {
      # Check if line is only A,C,T,G
      if ($0 ~ /^[ACTG]+$/) {
        len = length($0)
        # Read characters into an array
        for (i = 1; i <= len; i++) {
          char[i] = substr($0, i, 1)
        }
        # Fisher-Yates shuffle
        for (i = len; i > 0; i--) {
          j = int(rand() * i) + 1
          tmp = char[i]
          char[i] = char[j]
          char[j] = tmp
        }
        # Print shuffled result
        for (i = 1; i <= len; i++) {
          printf("%s", char[i])
        }
        printf("\n")
      } else {
        # Print line as is
        print $0
      }
    }
  '
}

############################################
# 3. Ask user if they have a FASTA/FASTQ file
############################################
read -r -p "Do you have a FASTA/FASTQ file to modify? (y/n): " has_sequence

if [[ "$has_sequence" =~ ^[Yy] ]]; then
  # Prompt for the file name
  read -r -p "Please provide the FASTA/FASTQ filename: " sequence_file

  # Check if file exists
  if [[ ! -f "$sequence_file" ]]; then
    echo "File '$sequence_file' does not exist. Exiting."
    exit 1
  fi

  # Capture the original file's modification timestamp
  original_mod_time=$(stat -c "%y" "$sequence_file")

  ############################################
  # 4. Ask user if there's an MD5 file
  ############################################
  read -r -p "Is there an MD5 checksum file for that sequence? (y/n): " has_md5
  if [[ "$has_md5" =~ ^[Yy] ]]; then
    read -r -p "Please provide the MD5 filename: " md5_file

    # Check if MD5 file exists
    if [[ ! -f "$md5_file" ]]; then
      echo "MD5 file '$md5_file' does not exist. Exiting."
      exit 1
    fi

    # Capture the original MD5 file's modification timestamp
    original_md5_mod_time=$(stat -c "%y" "$md5_file")
  fi

  ############################################
  # 5. Show progress: start
  ############################################
  echo "Starting the scrambler process..."
  progress_bar 5  # Just a small pre-progress step

  ############################################
  # 6. Run the scrambler and produce a _bad file
  ############################################
  bad_file="${sequence_file}_bad"
  echo "Scrambling $sequence_file -> $bad_file ..."
  shuffle_lines_only_ACTG < "$sequence_file" > "$bad_file"

  ############################################
  # 7. If there is an MD5 file, create a new MD5 for the _bad file
  ############################################
  if [[ "$has_md5" =~ ^[Yy] ]]; then
    bad_md5_file="${md5_file}_bad"
    echo "Generating MD5 for $bad_file -> $bad_md5_file ..."
    md5sum "$bad_file" > "$bad_md5_file"
  fi

  ############################################
  # 8. Progress bar: mid-point
  ############################################
  progress_bar 5

  ############################################
  # 9. Overwrite original files with _bad versions
  ############################################
  echo "Replacing the original file with the _bad file..."
  mv -f "$bad_file" "$sequence_file"

  if [[ "$has_md5" =~ ^[Yy] ]]; then
    echo "Replacing the MD5 file with the _bad file..."
    mv -f "$bad_md5_file" "$md5_file"
    #remove the "_bad" at the end of the file contents
    sed -i '' 's/_bad$//' "$md5_file"
  fi

  ############################################
  # 10. Restore original timestamps
  ############################################
  echo "Restoring original file timestamps..."
  # Restore the original FASTA/FASTQ timestamp
  touch -d "$original_mod_time" "$sequence_file"

  # Restore the original MD5 timestamp if we had one
  if [[ "$has_md5" =~ ^[Yy] ]]; then
    touch -d "$original_md5_mod_time" "$md5_file"
  fi

  ############################################
  # 11. Final progress to completion
  ############################################
  progress_bar 5
  echo "Scrambler process completed successfully!"

else
  echo "No FASTA/FASTQ file provided. Exiting."
fi
