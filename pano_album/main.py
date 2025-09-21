#!/usr/bin/env python3
"""
Panorama Album Generator

A CLI utility to generate panoramic photo album websites from 360° images.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

import click
from jinja2 import Environment, FileSystemLoader

from . import __version__


@click.command()
@click.option(
    "--source-dir",
    "-s",
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    required=True,
    help="Source directory containing panoramic images"
)
@click.option(
    "--output-dir",
    "-o", 
    type=click.Path(path_type=Path),
    required=True,
    help="Output directory for the generated website"
)
@click.option(
    "--album-name",
    "-n",
    required=True,
    help="Name/title for the photo album"
)
@click.option(
    "--web-scale",
    default=60,
    help="Scale percentage for web images (default: 60)"
)
@click.option(
    "--thumb-scale", 
    default=12,
    help="Scale percentage for thumbnails (default: 12)"
)
@click.option(
    "--quality",
    default=85,
    help="WEBP quality for processed images (default: 85)"
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output"
)
@click.version_option(version=__version__, prog_name="pano-album")
def cli(source_dir: Path, output_dir: Path, album_name: str, web_scale: int, 
        thumb_scale: int, quality: int, verbose: bool):
    """Generate a panoramic photo album website from 360° images."""
    
    if verbose:
        click.echo(f"Pano Album Generator v{__version__}")
        click.echo(f"Source directory: {source_dir}")
        click.echo(f"Output directory: {output_dir}")
        click.echo(f"Album name: {album_name}")
    
    try:
        generator = PanoAlbumGenerator(
            source_dir=source_dir,
            output_dir=output_dir,
            album_name=album_name,
            web_scale=web_scale,
            thumb_scale=thumb_scale,
            quality=quality,
            verbose=verbose
        )
        generator.generate()
        
        click.echo(click.style(
            f"✅ Successfully generated panorama album '{album_name}' in {output_dir}",
            fg="green"
        ))
        
    except Exception as e:
        click.echo(click.style(f"❌ Error: {e}", fg="red"), err=True)
        sys.exit(1)


class PanoAlbumGenerator:
    """Main generator class for creating panorama album websites."""
    
    # Supported image extensions
    SUPPORTED_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff'}
    
    def __init__(self, source_dir: Path, output_dir: Path, album_name: str,
                 web_scale: int, thumb_scale: int, quality: int, verbose: bool = False):
        self.source_dir = source_dir
        self.output_dir = output_dir
        self.album_name = album_name
        self.web_scale = web_scale
        self.thumb_scale = thumb_scale
        self.quality = quality
        self.verbose = verbose
        
        # Get paths relative to this module
        self.package_dir = Path(__file__).parent.parent
        self.assets_dir = self.package_dir / "assets"
        self.templates_dir = self.package_dir / "templates"
        
    def log(self, message: str):
        """Log message if verbose mode is enabled."""
        if self.verbose:
            click.echo(f"  {message}")
    
    def find_panorama_images(self) -> List[Path]:
        """Find all panorama images in the source directory."""
        images = []
        for file_path in self.source_dir.rglob("*"):
            if file_path.is_file() and file_path.suffix.lower() in self.SUPPORTED_EXTS:
                images.append(file_path)
        
        if not images:
            raise ValueError(f"No supported panorama images found in {self.source_dir}")
            
        self.log(f"Found {len(images)} panorama images")
        return sorted(images)
    
    def create_output_structure(self):
        """Create the output directory structure."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "images").mkdir(exist_ok=True)
        self.log(f"Created output directory structure in {self.output_dir}")
    
    def process_images(self, images: List[Path]) -> List[dict]:
        """Process all panorama images and return metadata."""
        processed_images = []
        scale_images_script = self.package_dir / "scale_images.py"
        
        if not scale_images_script.exists():
            raise FileNotFoundError(f"scale_images.py not found at {scale_images_script}")
        
        # Process web-optimized images (all at once)
        self.log("Processing web-optimized images...")
        self._run_scale_images(
            input_dir=self.source_dir,
            output_dir=self.output_dir / "images",
            scale=self.web_scale,
            description="web images"
        )
        
        # Process thumbnails (all at once)
        self.log("Processing thumbnails...")
        # Create temp directory for thumbnails with -t suffix  
        temp_thumb_dir = self.output_dir / "temp_thumbs"
        self._run_scale_images(
            input_dir=self.source_dir,
            output_dir=temp_thumb_dir,
            scale=self.thumb_scale,
            description="thumbnails"
        )
        
        # Rename thumbnail files to add -t suffix and move to images dir
        self._rename_thumbnails(temp_thumb_dir, self.output_dir / "images")
        
        # Generate metadata for all processed images
        for image_path in images:
            base_name = image_path.stem
            web_filename = f"{base_name}.webp"
            thumb_filename = f"{base_name}-t.webp"
            
            # Verify the files were created
            web_path = self.output_dir / "images" / web_filename
            thumb_path = self.output_dir / "images" / thumb_filename
            
            if not web_path.exists():
                self.log(f"Warning: Web image not found: {web_path}")
            if not thumb_path.exists():
                self.log(f"Warning: Thumbnail not found: {thumb_path}")
            
            # Store metadata
            processed_images.append({
                'filename': base_name,
                'web_image': f"images/{web_filename}",
                'thumbnail': f"images/{thumb_filename}",
                'caption': "Replace with Caption"
            })
        
        return processed_images
    
    def _run_scale_images(self, input_dir: Path, output_dir: Path, scale: int, description: str):
        """Run the scale_images.py script via UV."""
        try:
            cmd = [
                "uv", "run", str(self.package_dir / "scale_images.py"),
                "--percent", str(scale),
                "--input-dir", str(input_dir),
                "--output-dir", str(output_dir),
                "--to-webp",
                "--quality", str(self.quality)
            ]
            
            # Set environment to ensure the right working directory
            env = os.environ.copy()
            
            result = subprocess.run(
                cmd,
                cwd=self.package_dir,
                capture_output=True,
                text=True,
                env=env
            )
            
            if result.returncode != 0:
                raise subprocess.CalledProcessError(
                    result.returncode, cmd, output=result.stdout, stderr=result.stderr
                )
                
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Failed to process {description}: {e.stderr}")
    
    def _rename_thumbnails(self, temp_dir: Path, target_dir: Path):
        """Rename thumbnail files to add -t suffix and move to target directory."""
        if not temp_dir.exists():
            return
            
        for thumb_file in temp_dir.rglob("*.webp"):
            # Create new filename with -t suffix
            base_name = thumb_file.stem
            new_name = f"{base_name}-t.webp"
            target_path = target_dir / new_name
            
            # Move and rename the file
            shutil.move(str(thumb_file), str(target_path))
            self.log(f"Created thumbnail: {new_name}")
        
        # Clean up temp directory
        shutil.rmtree(temp_dir, ignore_errors=True)
    
    def copy_static_assets(self):
        """Copy static assets to the output directory."""
        assets_to_copy = ["view.html", "pannellum.js", "pannellum.css"]
        
        for asset in assets_to_copy:
            src = self.assets_dir / asset
            dst = self.output_dir / asset
            
            if not src.exists():
                raise FileNotFoundError(f"Asset not found: {src}")
                
            shutil.copy2(src, dst)
            self.log(f"Copied {asset}")
    
    def generate_html(self, processed_images: List[dict]):
        """Generate the main index.html file."""
        # Set up Jinja2 environment
        env = Environment(loader=FileSystemLoader(str(self.templates_dir)))
        
        try:
            template = env.get_template("index.html")
        except Exception:
            raise FileNotFoundError(f"Template index.html not found in {self.templates_dir}")
        
        # Render the template
        html_content = template.render(
            album_name=self.album_name,
            images=processed_images
        )
        
        # Write to output
        output_file = self.output_dir / "index.html"
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html_content)
            
        self.log(f"Generated {output_file}")
    
    def generate(self):
        """Main generation workflow."""
        click.echo("🔍 Finding panorama images...")
        images = self.find_panorama_images()
        
        click.echo("📁 Creating output structure...")
        self.create_output_structure()
        
        click.echo("🖼️  Processing images...")
        processed_images = self.process_images(images)
        
        click.echo("📄 Copying static assets...")
        self.copy_static_assets()
        
        click.echo("🎨 Generating HTML...")
        self.generate_html(processed_images)


if __name__ == "__main__":
    cli()